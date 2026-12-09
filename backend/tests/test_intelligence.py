"""Context-aware water and energy intelligence over synthetic, clearly invented observations."""
from datetime import datetime, timedelta, timezone

import pytest

from tests.facility_fixtures import make_device, make_site, metric, staff
from tests.intel_fixtures import (SCHEDULE, TARIFFS, as_of_time, bulk_history, counter, feed, is_open, quarter_hours, site_with)

UTC = timezone.utc
pytestmark = pytest.mark.usefixtures("bulk_history")


def get(client, site, kind, as_of, days=21, **q):
    r = client.get("/v1/sites/%s/intelligence/%s" % (site, kind), params=dict(as_of=as_of.isoformat(), days=days, **q))
    assert r.status_code == 200, r.text
    return r.json()[kind]


def types(result):
    return {s["type"] for s in result["signals"]}


def test_water_signals_are_contextual_evidenced_and_costed(token_for):
    client = staff(token_for, "intel-water")
    as_of = as_of_time()
    site, device, token = site_with(client, [
        metric("water", "water_volume", "counter", expected_interval_s=900, source="municipal"),
        metric("tank", "tank_level_pct", "instant", expected_interval_s=900),
        metric("pump", "equipment_state", "state", expected_interval_s=900, max_hold_s=3600, role="pump")])
    leak_from = as_of - timedelta(hours=5)
    feed(device, token, "water", "L", counter(as_of, 21, lambda t: (400 if is_open(t) else 20) + (150 if t >= leak_from and not is_open(t) else 0) + (t.hour % 3)))
    feed(device, token, "tank", "%", [(t, 97.0 if t >= as_of - timedelta(hours=1) else 55.0 + (t.hour % 5)) for t in quarter_hours(as_of, 21)])
    feed(device, token, "pump", "state", [(t, 1 if (t.hour == 9 or t >= as_of - timedelta(hours=2)) else 0) for t in quarter_hours(as_of, 21)])
    water = get(client, site, "water", as_of)
    assert water["status"] == "ok"
    kinds = types(water)
    assert {"water_continuous_off_hours_flow", "water_abnormal_consumption", "tank_overflow_risk", "pump_running_with_full_tank"} <= kinds
    abnormal = next(s for s in water["signals"] if s["type"] == "water_abnormal_consumption")
    assert abnormal["evidence"]["baseline_samples"] >= 4 and abnormal["evidence"]["excess_l"] > 0
    assert abnormal["evidence"]["financial"]["status"] == "estimate" and abnormal["evidence"]["financial"]["kind"] == "projected_not_verified"
    assert "not proof" in abnormal["interpretation"]
    meter = next(m for m in water["meters"] if m.get("metric") == "water")
    assert meter["forecast"]["status"] == "ok" and meter["forecast"]["comparable_days"] >= 3
    assert water["by_source_l"]["municipal"] > 0
    assert water["tank_limits"]["source"].startswith("defaults")
    assert water["water_balance"]["status"] == "insufficient_data"          # no child meters declared
    assert water["recommendations"] and all("approval" in r["requires"] for r in water["recommendations"])


def test_steady_use_produces_no_signals(token_for):
    client = staff(token_for, "intel-steady")
    as_of = as_of_time()
    site, device, token = site_with(client, [metric("water", "water_volume", "counter", expected_interval_s=900)])
    feed(device, token, "water", "L", counter(as_of, 21, lambda t: (400 if is_open(t) else 20) + (t.hour % 3)))
    water = get(client, site, "water", as_of)
    assert water["signals"] == []


def test_insufficient_data_is_explicit(token_for):
    client = staff(token_for, "intel-thin")
    as_of = as_of_time()
    site, device, token = site_with(client, [metric("water", "water_volume", "counter", expected_interval_s=900)])
    feed(device, token, "water", "L", counter(as_of, 0, lambda t: 100)[-3:])
    meter = get(client, site, "water", as_of)["meters"][0]
    assert meter["analysis"]["status"] == "insufficient_data" and meter["analysis"]["needs"]
    empty = make_site(client, name="Empty site", facility_type="custom", timezone="UTC")
    assert get(client, empty, "water", as_of)["status"] == "insufficient_data"
    assert get(client, empty, "energy", as_of)["needs"]


def test_no_tariff_means_no_invented_cost(token_for):
    client = staff(token_for, "intel-notariff")
    as_of = as_of_time()
    site = make_site(client, facility_type="custom", timezone="UTC", schedules=SCHEDULE)
    device, token = make_device(client, site, [metric("water", "water_volume", "counter", expected_interval_s=900)])
    feed(device, token, "water", "L", counter(as_of, 21, lambda t: (400 if is_open(t) else 20) + (300 if t > as_of - timedelta(hours=5) and not is_open(t) else 0)))
    signals = [s for s in get(client, site, "water", as_of)["signals"] if s["type"] == "water_abnormal_consumption"]
    assert signals and signals[0]["evidence"]["financial"]["status"] == "insufficient_data"


def test_meter_hierarchy_water_balance(token_for):
    client = staff(token_for, "intel-balance")
    as_of = as_of_time()
    site = make_site(client, facility_type="custom", timezone="UTC", schedules=SCHEDULE, tariffs=TARIFFS)
    main, main_token = make_device(client, site, [metric("main", "water_volume", "counter", expected_interval_s=900, role="main")])
    sub, sub_token = make_device(client, site, [metric("sub", "water_volume", "counter", expected_interval_s=900, parent="%s:main" % main)])
    feed(main, main_token, "main", "L", counter(as_of, 21, lambda t: 400 if is_open(t) else 40))
    feed(sub, sub_token, "sub", "L", counter(as_of, 21, lambda t: 250 if is_open(t) else 10))
    water = get(client, site, "water", as_of)
    balance = water["water_balance"][0]
    assert balance["parent"] == "%s:main" % main and balance["unaccounted_pct"] > 10
    assert "water_balance_gap" in types(water)


def test_energy_scheduled_split_solar_and_unscheduled_base_load(token_for):
    client = staff(token_for, "intel-energy")
    as_of = as_of_time()
    site, device, token = site_with(client, [
        metric("kwh", "electricity_energy", "counter", expected_interval_s=900, group="common_area"),
        metric("kw", "electricity_power", "instant", expected_interval_s=900),
        metric("solar", "solar_energy", "counter", expected_interval_s=900),
        metric("ac", "equipment_state", "state", expected_interval_s=900, max_hold_s=3600, role="hvac")])
    base_from = as_of - timedelta(hours=5)
    feed(device, token, "kwh", "kWh", counter(as_of, 21, lambda t: (30 if is_open(t) else 3) + (20 if t >= base_from and not is_open(t) else 0)))
    feed(device, token, "kw", "kW", [(t, 31.0 if is_open(t) else 3.0) for t in quarter_hours(as_of, 21)])
    feed(device, token, "solar", "kWh", counter(as_of, 21, lambda t: 8 if 9 <= t.hour < 16 else 0))
    feed(device, token, "ac", "state", [(t, 1 if is_open(t) else 0) for t in quarter_hours(as_of, 21)])
    energy = get(client, site, "energy", as_of)
    assert energy["status"] == "ok"
    meter = next(m for m in energy["meters"] if m.get("metric") == "kwh")
    assert meter["scheduled_kwh"] > meter["unscheduled_kwh"] > 0 and meter["forecast"]["status"] == "ok"
    assert {"energy_abnormal_load", "energy_unscheduled_usage"} <= types(energy)
    assert energy["solar"]["generated_kwh"] > 0 and 0 < energy["solar"]["share_of_consumption_pct"] < 100
    assert energy["by_group_kwh"]["common_area"] > 0
    cost = next(s for s in energy["signals"] if s["type"] == "energy_abnormal_load")["evidence"]["financial"]
    assert cost["status"] == "estimate" and cost["currency"] == "INR"
    peak = next(m for m in energy["meters"] if m.get("metric") == "kw")
    assert peak["peak_kw"] == 31.0 and peak["limit"]["status"] == "insufficient_data"
    assert get(client, site, "energy", as_of)["solar"]["generated_kwh"] == energy["solar"]["generated_kwh"]   # deterministic


def test_intelligence_is_tenant_scoped_and_validated(token_for):
    owner = staff(token_for, "intel-a")
    site, _, _ = site_with(owner, [metric("water", "water_volume", "counter")])
    assert staff(token_for, "intel-b").get("/v1/sites/%s/intelligence" % site).status_code == 404
    assert owner.get("/v1/sites/%s/intelligence?days=1" % site).status_code == 422
    future = (datetime.now(UTC) + timedelta(days=2)).isoformat()
    assert owner.get("/v1/sites/%s/intelligence/water" % site, params=dict(as_of=future)).status_code == 422
    assert owner.get("/v1/sites/%s/intelligence" % site).status_code == 200
