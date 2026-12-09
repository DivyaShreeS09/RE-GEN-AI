"""File analysis reads local days and hours in the zone it is given; the same readings through a meter give the same results.

The expected daily totals are grouped here with the standard library, independently of both code paths.
"""
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from tests.facility_fixtures import make_device, make_site, metric, staff
from tests.intel_fixtures import bulk_history, feed  # noqa: F401  (bulk_history is a fixture)

UTC = timezone.utc

# zone, local midnight that ends the evaluation window. New York has a 25-hour day on 2026-11-01 and Sydney a 23-hour day on
# 2026-10-04, both inside the 90 days telemetry accepts; India and UTC never change.
CASES = {
    "india": ("Asia/Kolkata", datetime(2026, 11, 20)),
    "utc": ("UTC", datetime(2026, 11, 20)),
    "new_york_fall_back": ("America/New_York", datetime(2026, 11, 3)),
    "sydney_spring_forward": ("Australia/Sydney", datetime(2026, 10, 6)),
}
DAYS = 16


def usage(local):
    """Invented hourly consumption by local hour: a daytime plateau, a small night load, a larger weekend load."""
    return 400.0 + 5 * local.hour if 8 <= local.hour < 20 else 40.0 + (10 if local.weekday() >= 5 else 0)


def series(zone, end_naive, extra_hours=()):
    """[(instant at the middle of each local hour, value, local start)] for DAYS local days ending at local midnight `end_naive`."""
    info = ZoneInfo(zone)
    end = end_naive.replace(tzinfo=info).astimezone(UTC)
    rows, instant = [], (end - timedelta(days=DAYS)).astimezone(info).replace(hour=0, minute=0).astimezone(UTC)
    while instant < end:
        local = instant.astimezone(info)
        extra = 300.0 if local.replace(tzinfo=None) in extra_hours else 0.0
        rows.append((instant + timedelta(minutes=30), usage(local) + extra, local))
        instant += timedelta(hours=1)
    return rows


def expected_daily(rows):
    days = defaultdict(float)
    for _, value, local in rows:
        days[local.date().isoformat()] += value
    return {day: round(total, 3) for day, total in days.items()}


def meter_site(client, zone, rows):
    site = make_site(client, facility_type="custom", timezone=zone, policies=dict(raw_retention_days=3650, rollup_retention_days=3650),   # fixed calendar dates must not age out of retention
                     schedules=[dict(name="Open", days=["mon", "tue", "wed", "thu", "fri", "sat", "sun"], start="08:00", end="20:00")])
    device, token = make_device(client, site, [metric("main", "water_volume", "interval", expected_interval_s=3600)])
    feed(device, token, "main", "L", [(at, value) for at, value, _ in rows])
    return site, device


def upload(client, rows, zone, stamp="offset"):
    header = "timestamp,usage_liters,location,meter_id,scheduled"
    def clock(at):
        if stamp == "offset":
            return at.isoformat()
        return (at - timedelta(minutes=30)).astimezone(ZoneInfo(zone)).replace(tzinfo=None).isoformat()
    body = [header] + ["%s,%s,Zone,M1,%s" % (clock(at), value, "yes" if 8 <= local.hour < 20 else "no") for at, value, local in rows]
    return client.post("/analyze/upload", data=dict(timezone=zone) if zone else {}, files={"water_file": ("w.csv", chr(10).join(body), "text/csv")})


@pytest.mark.parametrize("case", list(CASES))
def test_daily_totals_follow_the_local_days_of_the_zone_in_both_paths(token_for, bulk_history, case):  # noqa: F811
    zone, end = CASES[case]
    rows = series(zone, end)
    expected = expected_daily(rows)
    client = staff(token_for, "tz-" + case.replace("_", "-"))
    site, device = meter_site(client, zone, rows)
    first, last = rows[0][0], rows[-1][0]
    buckets = client.get("/v1/devices/%s/aggregates" % device, params=dict(
        metric="main", resolution="day", start=(first - timedelta(days=1)).isoformat(), end=(last + timedelta(days=1)).isoformat())).json()["buckets"]
    from_meter = {b["start"][:10]: round(b["total"], 3) for b in buckets if b["total"] is not None}
    reply = upload(client, rows, zone)
    assert reply.status_code == 200, reply.text
    profile = reply.json()["water"]["resource_profile"]
    from_file = {d["date"]: d["amount"] for d in profile["daily_totals"]}
    assert profile["timezone"] == zone
    assert from_meter == expected
    assert from_file == expected


@pytest.mark.parametrize("case", ["india", "utc", "new_york_fall_back"])
def test_the_same_readings_flag_the_same_hours_in_both_paths(token_for, bulk_history, case):  # noqa: F811
    zone, end = CASES[case]
    closed = [end - timedelta(days=1) + timedelta(hours=h) for h in range(1, 6)]        # 01:00 to 06:00 local on the last day
    rows = series(zone, end, extra_hours=closed)
    client = staff(token_for, "tz-flags-" + case.replace("_", "-"))
    site, _ = meter_site(client, zone, rows)
    reply = upload(client, rows, zone)
    assert reply.status_code == 200, reply.text
    result = reply.json()["water"]
    last_day = rows[-1][0] - timedelta(hours=24)
    from_file = {datetime.fromisoformat(e["start"]) + timedelta(hours=i) for e in result["anomaly_events"] for i in range(len(e["anomaly_hours"]))}
    from_file = {h for h in from_file if h >= last_day - timedelta(minutes=30)}
    facility = client.get("/v1/sites/%s/intelligence" % site, params=dict(as_of=rows[-1][0].isoformat(), days=14)).json()["water"]
    from_meter = {datetime.fromisoformat(s["evidence"]["hour_start"]) for s in facility["signals"] if s["type"] == "water_abnormal_consumption"}
    assert from_file and from_file == from_meter, (sorted(from_file), sorted(from_meter))
    assert {h.astimezone(ZoneInfo(zone)).replace(tzinfo=None) for h in from_file} <= set(closed)


def test_an_explicit_offset_keeps_its_instant_whatever_zone_is_chosen(token_for, bulk_history):  # noqa: F811
    zone, end = CASES["new_york_fall_back"]
    rows = series(zone, end)
    client = staff(token_for, "tz-offset")
    totals = []
    for chosen in ("UTC", "Asia/Kolkata", zone):
        reply = upload(client, rows, chosen)
        assert reply.status_code == 200, reply.text
        profile = reply.json()["water"]["resource_profile"]
        totals.append(round(sum(d["amount"] for d in profile["daily_totals"]), 3))
    assert len(set(totals)) == 1 and totals[0] == round(sum(v for _, v, _ in rows), 3)


def test_clock_times_without_an_offset_use_the_chosen_zone_and_ambiguous_ones_are_refused(token_for, bulk_history):  # noqa: F811
    client = staff(token_for, "tz-naive")
    zone, end = CASES["india"]
    rows = series(zone, end)
    reply = upload(client, rows, zone, stamp="local")
    assert reply.status_code == 200, reply.text
    assert {d["date"]: d["amount"] for d in reply.json()["water"]["resource_profile"]["daily_totals"]} == expected_daily(rows)
    ny, ny_end = CASES["new_york_fall_back"]
    refused = upload(client, series(ny, ny_end), ny, stamp="local")          # 01:00 to 02:00 happens twice on 2026-11-01
    assert refused.status_code == 422 and "UTC offset" in refused.text


def test_an_unknown_zone_is_refused_and_the_default_is_stated(token_for):
    client = staff(token_for, "tz-bad")
    for bad in ("Mars/Olympus", "../etc/passwd", "x" * 70):
        reply = client.post("/analyze/upload", data=dict(timezone=bad), files={"water_file": ("w.csv", "timestamp,usage_liters\n2026-11-01T00:00:00+00:00,5\n", "text/csv")})
        assert reply.status_code in (422,), (bad, reply.status_code)
    ok = client.post("/analyze/upload", files={"water_file": ("w.csv", "timestamp,usage_liters\n2026-11-01T00:00:00+00:00,5\n", "text/csv")})
    assert ok.status_code == 200 and ok.json()["water"]["resource_profile"]["timezone"] == "Asia/Kolkata"


def test_a_reading_stamped_exactly_on_the_hour_is_the_one_documented_convention_difference(token_for, bulk_history):  # noqa: F811
    """Meters follow hardware API v1: a reading stamped on a boundary is the consumption of the interval that ENDS there. An
    uploaded hourly row is read as the hour that STARTS at its stamp, as most utility exports label them. Hand calculation for
    72 hourly readings of 10 + hour-of-day litres from 2026-12-01T00:00Z: a day holds 24 * 10 + (0 + ... + 23) = 516 L."""
    client = staff(token_for, "tz-boundary")
    site = make_site(client, facility_type="custom", timezone="UTC")
    device, token = make_device(client, site, [metric("i", "water_volume", "interval", expected_interval_s=3600)])
    start = datetime(2026, 12, 1, tzinfo=UTC)
    rows = [(start + timedelta(hours=h), 10.0 + h % 24) for h in range(72)]
    feed(device, token, "i", "L", rows)
    buckets = client.get("/v1/devices/%s/aggregates" % device, params=dict(
        metric="i", resolution="day", start="2026-11-30T00:00:00Z", end="2026-12-05T00:00:00Z")).json()["buckets"]
    from_meter = {b["start"][:10]: b["total"] for b in buckets if b["total"] is not None}
    # The 00:00 reading of each day (10 L) belongs to the previous day; the last one, 2026-12-03T23:00, is still on 12-03.
    assert from_meter == {"2026-11-30": 10.0, "2026-12-01": 516.0, "2026-12-02": 516.0, "2026-12-03": 506.0}
    body = "timestamp,usage_liters,location,meter_id\n" + "\n".join("%s,%s,Z,M1" % (at.isoformat(), value) for at, value in rows)
    reply = client.post("/analyze/upload", data=dict(timezone="UTC"), files={"water_file": ("w.csv", body, "text/csv")})
    assert reply.status_code == 200, reply.text
    assert {d["date"]: d["amount"] for d in reply.json()["water"]["resource_profile"]["daily_totals"]} == {
        "2026-12-01": 516.0, "2026-12-02": 516.0, "2026-12-03": 516.0}
