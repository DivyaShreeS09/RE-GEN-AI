"""The same readings must give the same numbers in trends, intelligence (dashboard and Digital Twin) and reports."""
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pandas as pd
import pytest

from agents.water_agent import analyze_water
from core.data_processor import validate_energy_df, validate_water_df

from tests.facility_fixtures import calibrate, make_device, make_site, metric, staff
from tests.intel_fixtures import bulk_history, counter, feed, site_with  # noqa: F401  (bulk_history is a fixture)

UTC = timezone.utc


def test_one_week_of_readings_totals_identically_everywhere(token_for, bulk_history):  # noqa: F811
    client = staff(token_for, "consistency")
    end = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=1)
    site, device, token = site_with(client, [metric("main", "water_volume", "counter", expected_interval_s=900)])
    feed(device, token, "main", "L", counter(end, 8, lambda t: 40 if 8 <= t.hour < 20 else 4))
    start, last_day = end - timedelta(days=7), (end - timedelta(days=1)).date()

    buckets = client.get("/v1/devices/%s/aggregates" % device, params=dict(metric="main", resolution="day", start=start.isoformat(), end=end.isoformat())).json()["buckets"]
    trend = round(sum(b["total"] for b in buckets), 3)
    intelligence = client.get("/v1/sites/%s/intelligence" % site, params=dict(as_of=end.isoformat(), days=7)).json()["water"]["meters"][0]
    report = client.get("/v1/sites/%s/report" % site, params=dict(start=start.date().isoformat(), end=last_day.isoformat())).json()
    reported = next(m for m in report["consumption"]["meters"] if m["device_id"] == device)

    expected = 7 * (12 * 40 + 12 * 4)
    assert abs(trend - expected) < 0.01
    assert intelligence["total_l"] == reported["total"] == trend
    assert intelligence["total_status"] == reported["status"] == "complete"
    assert intelligence["coverage"] == reported["coverage"]


def test_facility_intelligence_never_prices_without_a_documented_tariff(token_for, bulk_history):  # noqa: F811
    client = staff(token_for, "consistency-tariff")
    end = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=1)
    site = make_site(client, facility_type="custom", timezone="UTC")
    device, token = make_device(client, site, [metric("main", "water_volume", "counter")])
    calibrate(client, device)
    feed(device, token, "main", "L", counter(end, 29, lambda t: 500 if t >= end - timedelta(hours=3) else 10))
    water = client.get("/v1/sites/%s/intelligence" % site, params=dict(as_of=end.isoformat(), days=29)).json()["water"]
    priced = [s["evidence"]["financial"] for s in water["signals"] if "financial" in s["evidence"]]
    assert priced, "the spike should raise a signal that carries a financial field"
    assert all(p["status"] == "insufficient_data" and "amount" not in p for p in priced)


DATA = Path(__file__).resolve().parents[1] / "data"


def test_the_demo_is_exactly_an_upload_of_the_demo_files(token_for):
    client = staff(token_for, "consistency-demo")
    files = {name + "_file": ("demo_%s.csv" % name, (DATA / ("demo_%s.csv" % name)).read_bytes(), "text/csv") for name in ("water", "energy")}
    upload = client.post("/analyze/upload", files=files).json()
    for name in ("water", "energy"):
        demo = client.get("/analyze/" + name).json()
        for key in ("anomaly_events", "off_hours_signals", "resource_profile", "severity", "total_wasted_liters" if name == "water" else "total_wasted_kwh"):
            assert demo[key] == upload[name][key], (name, key)
        assert demo["anomaly_events"], "the demo files contain detectable events"


# demo meter -> (validator, value column, place column, quantity, unit, schedule days, opening, closing)
METERS = {
    "W-ACAD": (validate_water_df, "usage_liters", "location", "water_volume", "L", ["mon", "tue", "wed", "thu", "fri", "sat"], "08:00", "18:00"),
    "E-LAB": (validate_energy_df, "usage_kwh", "zone", "electricity_energy", "kWh", ["mon", "tue", "wed", "thu", "fri", "sat"], "08:00", "20:00"),
}


@pytest.mark.parametrize("meter", list(METERS))
def test_equal_readings_and_schedule_give_the_same_findings_in_upload_and_facility(token_for, bulk_history, meter):  # noqa: F811
    validate, column, place, quantity, unit, days, opening, closing = METERS[meter]
    name = "water" if column == "usage_liters" else "energy"
    # Hourly consumption of this meter as the upload validator derives it from the demo file (counter differences for energy).
    frame, info = validate(pd.read_csv(DATA / ("demo_%s.csv" % name), dtype=str))
    assert info["valid"]
    frame = frame[frame["device_id"] == meter]
    values = {pd.Timestamp(t).tz_convert("Asia/Kolkata").to_pydatetime(): v for t, v in zip(frame["timestamp"], frame[column])}
    # Telemetry refuses old timestamps, so move by whole weeks: weekdays and hours are unchanged.
    shift = timedelta(weeks=(datetime.now(UTC).date() - date(2026, 10, 26)).days // 7 - 1)
    values = {at + shift: v for at, v in values.items()}
    first = date(2026, 10, 5) + shift

    def scheduled(at):
        return ["mon", "tue", "wed", "thu", "fri", "sat", "sun"][at.weekday()] in days and opening <= at.strftime("%H:%M") < closing

    client = staff(token_for, "consistency-detect-" + meter.lower())
    site = make_site(client, facility_type="custom", timezone="Asia/Kolkata",
                     schedules=[dict(name="Open", days=days, start=opening, end=closing)])
    device, token = make_device(client, site, [metric("main", quantity, "interval", expected_interval_s=3600)])
    feed(device, token, "main", unit, [(at + timedelta(minutes=30), float(v)) for at, v in sorted(values.items())])

    compared = 0
    for day in range(10, 22):
        end = datetime.fromisoformat("%sT00:00:00+05:30" % (first + timedelta(days=day)))
        window = {at: v for at, v in values.items() if end - timedelta(days=14) <= at < end}
        rows = ["date,hour,%s,%s,meter_id,scheduled" % (column, place)]
        rows += ["%s,%d,%r,Zone,%s,%s" % (at.date(), at.hour, float(v), meter, "yes" if scheduled(at) else "no") for at, v in sorted(window.items())]
        uploaded = client.post("/analyze/upload", files={name + "_file": ("w.csv", "\n".join(rows), "text/csv")}).json()[name]
        facility = client.get("/v1/sites/%s/intelligence" % site, params=dict(as_of=end.isoformat(), days=14)).json()[name]
        excess = uploaded["total_wasted_liters" if name == "water" else "total_wasted_kwh"]
        assert facility["meters"][0]["baseline_excess"]["quantity"] == pytest.approx(excess, abs=0.1)
        last_day = {(datetime.fromisoformat(e["start"]) + timedelta(hours=i)).isoformat() for e in uploaded["anomaly_events"]
                    for i in range(len(e["anomaly_hours"])) if datetime.fromisoformat(e["start"]) + timedelta(hours=i) >= end - timedelta(hours=24)}
        kind = "water_abnormal_consumption" if name == "water" else "energy_abnormal_load"
        signalled = {s["evidence"]["hour_start"] for s in facility["signals"] if s["type"] == kind}
        assert {datetime.fromisoformat(h).astimezone(end.tzinfo) for h in signalled} == {datetime.fromisoformat(h) for h in last_day}
        compared += len(last_day)
    assert compared > 0, "at least one flagged hour must have been compared"


def _both_paths(token_for, tenant, readings, unit, upload_unit, zone="Asia/Kolkata"):
    """Totals of the same cumulative readings through meter ingestion and through a file upload."""
    client = staff(token_for, tenant)
    site = make_site(client, facility_type="custom", timezone=zone)
    device, token = make_device(client, site, [metric("main", "water_volume", "counter", expected_interval_s=3600)])
    feed(device, token, "main", unit, readings)
    first, last = readings[0][0], readings[-1][0]
    buckets = client.get("/v1/devices/%s/aggregates" % device, params=dict(
        metric="main", resolution="day", start=(first - timedelta(days=1)).isoformat(), end=(last + timedelta(days=1)).isoformat())).json()["buckets"]
    rows = ["timestamp,reading_type,unit,value,location,meter_id"]
    rows += ["%s,cumulative,%s,%s,Zone,M1" % (at.isoformat(), upload_unit, value) for at, value in readings]
    uploaded = client.post("/analyze/upload", files={"water_file": ("w.csv", chr(10).join(rows), "text/csv")}).json()["water"]
    return sum(b["total"] or 0 for b in buckets), uploaded["resource_profile"]["by_zone"][0]["amount"]


def _midnight():
    return (datetime.now(UTC) - timedelta(days=3)).replace(hour=0, minute=0, second=0, microsecond=0)


@pytest.mark.parametrize("case,hours", [("complete", range(24)), ("gap", [h for h in range(24) if not 8 <= h < 14]),
                                        ("one-missing", [h for h in range(24) if h != 9]), ("irregular", [0, 1, 2, 3, 5, 6, 11, 12, 23])])
def test_counter_totals_agree_with_gaps_missing_and_irregular_readings(token_for, bulk_history, case, hours):  # noqa: F811
    readings = [(_midnight() + timedelta(hours=h), 100 + 10 * h) for h in hours]
    meter, uploaded = _both_paths(token_for, "consistency-" + case, readings, "L", "L")
    assert meter == uploaded == pytest.approx(230)


def test_counter_totals_agree_across_unit_conversion_and_timezone(token_for, bulk_history):  # noqa: F811
    readings = [(_midnight() + timedelta(hours=h), round(1 + 0.01 * h, 2)) for h in range(24)]
    meter, uploaded = _both_paths(token_for, "consistency-units", readings, "m3", "m3", zone="America/New_York")
    assert meter == pytest.approx(230) and uploaded == pytest.approx(230)


def test_consumption_across_a_gap_is_totalled_but_never_flagged():
    stamps = [datetime(2026, 10, 1, tzinfo=UTC) + timedelta(hours=h) for h in range(24 * 12)]
    stamps = [at for at in stamps if not (at.day == 11 and 2 <= at.hour < 14)]
    start = stamps[0]
    frame, info = validate_water_df(pd.DataFrame(dict(
        timestamp=[at.isoformat() for at in stamps], meter_id="M1", location="Zone",
        cumulative_liters=[10 * int((at - start).total_seconds() // 3600) for at in stamps])))
    result = analyze_water(frame, is_uploaded=True, rate=None)
    assert info["gap_quantity"] == 130 and frame["usage_liters"].sum() == 10 * (24 * 12 - 1)
    assert result["anomaly_events"] == [] and result["resource_profile"]["estimated_quantity"] == 130
