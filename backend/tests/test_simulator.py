from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from main import app
from scripts.simulator import ClientTransport, Fault, PROFILES, Simulator, last_local
from tests.facility_fixtures import staff

UTC = timezone.utc


def simulate(token_for, tenant, profile, hours=24, end=None, faults=(), seed=3, step=300):
    admin = staff(token_for, tenant)
    simulator = Simulator(ClientTransport(admin), {"Authorization": token_for(tenant, "admin")}, seed)
    end = end or last_local(3, 40, PROFILES[profile]["config"]["timezone"])
    begin = end - timedelta(hours=hours)
    sim = simulator.start(profile, begin, step)
    report = simulator.run(sim, begin, end, step, [f(begin, end) if callable(f) else f for f in faults])
    return admin, simulator, sim, report, begin, end


def fault(name, hours_before_end=4, hours_after=0, **params):
    return lambda begin, end: Fault(name, end - timedelta(hours=hours_before_end), end + timedelta(hours=hours_after), params)


def analysis(admin, sim, end):
    body = admin.get("/v1/sites/%s/analysis" % sim.id, params=dict(as_of=end.isoformat())).json()
    return body, {(f["type"], f.get("threshold_id")) for f in body["findings"]}


@pytest.mark.parametrize("profile", sorted(PROFILES))
def test_every_demonstration_profile_runs_clean_and_isolated(token_for, profile):
    admin, simulator, sim, report, begin, end = simulate(token_for, "sim-" + profile, profile)
    assert report["physical_integration_verified"] is False and "not evidence of physical hardware" in report["notice"]
    stats = report["devices"].values()
    assert sum(d["accepted"] for d in stats) > 1000 and sum(d["rejected"] + d["conflict"] + d["http_errors"] for d in stats) == 0
    body, found = analysis(admin, sim, end)
    assert body["data_origin"] == "simulated" and not {f for f in found if f[0] == "threshold"}, found
    site = admin.get("/v1/sites/%s" % sim.id).json()
    assert site["data_origin"] == "simulated" and site["config"]["facility_type"] == PROFILES[profile]["config"]["facility_type"]
    assert all(admin.get("/v1/devices/%s/health" % d.id).json()["data_origin"] == "simulated" for d in sim.devices)


def test_simulated_devices_cannot_enter_real_sites_or_other_tenants(token_for):
    admin, simulator, sim, report, begin, end = simulate(token_for, "sim-iso-a", "hotel", hours=4)
    intruder = staff(token_for, "sim-iso-b")
    assert intruder.get("/v1/sites/%s/hierarchy" % sim.id).status_code == 404
    assert intruder.get("/v1/devices").json() == []
    real = intruder.post("/v1/sites", json=dict(name="Real", config=dict(facility_type="hotel", timezone="UTC", currency="INR", pin="400001"))).json()["id"]
    metrics = [d for d in PROFILES["hotel"]["devices"]][0]
    refused = intruder.post("/v1/devices", json=dict(name="x", site_id=real, simulated=True, metrics=[dict(key="a", quantity="water_volume", kind="counter")]))
    assert refused.status_code == 422


def test_runs_are_reproducible_and_idempotent(token_for):
    admin = staff(token_for, "sim-repro")
    simulator = Simulator(ClientTransport(admin), {"Authorization": token_for("sim-repro", "admin")}, seed=11)
    end = last_local(3, 40, "Asia/Kolkata")
    begin = end - timedelta(hours=6)
    sim = simulator.start("university", begin)
    first = simulator.run(sim, begin, end)
    accepted = sum(d["accepted"] for d in first["devices"].values())
    # A second, identical run against a fresh site.
    again = Simulator(ClientTransport(admin), {"Authorization": token_for("sim-repro", "admin")}, seed=11)
    other = again.start("university", begin, suffix=" second")
    second = again.run(other, begin, end)
    assert sum(d["accepted"] for d in second["devices"].values()) == accepted
    # Identical seeds produce identical values.
    a = admin.get("/v1/devices/%s/observations" % sim.devices[0].id, params=dict(metric="water", start=begin.isoformat(), end=end.isoformat(), limit=5000)).json()
    b = admin.get("/v1/devices/%s/observations" % other.devices[0].id, params=dict(metric="water", start=begin.isoformat(), end=end.isoformat(), limit=5000)).json()
    assert [(o["observed_at"], o["raw_value"]) for o in a["observations"]] == [(o["observed_at"], o["raw_value"]) for o in b["observations"]] and a["observations"]
    # Re-sending the same simulation to the same devices replays batches without duplicating data.
    simulator.reset(sim, begin)
    replay = simulator.run(sim, begin, end)
    assert all(d["replayed_batches"] == d["batches"] > 0 for d in replay["devices"].values())
    b = admin.get("/v1/devices/%s/observations" % sim.devices[0].id, params=dict(metric="water", start=begin.isoformat(), end=end.isoformat(), limit=5000)).json()
    assert len(b["observations"]) == len(a["observations"])


def test_water_leak_is_detected_outside_schedule(token_for):
    admin, simulator, sim, report, begin, end = simulate(token_for, "sim-leak", "university", faults=[fault("leak", 8, lpm=4.0)])
    body, found = analysis(admin, sim, end)
    assert ("threshold", "night-flow") in found
    assert not [f for f in body["findings"] if f.get("threshold_id") in ("tank-overflow", "tank-low")]


def test_tank_overflow_low_level_and_pump_runtime(token_for):
    admin, simulator, sim, report, begin, end = simulate(token_for, "sim-tank-a", "apartment", faults=[fault("tank_overflow", 4)])
    _, found = analysis(admin, sim, end)
    assert ("threshold", "tank-overflow") in found and ("threshold", "pump-runtime") in found
    admin, simulator, sim, report, begin, end = simulate(token_for, "sim-tank-b", "apartment", faults=[fault("low_level", 5, extra_lpm=60.0)])
    _, found = analysis(admin, sim, end)
    assert ("threshold", "tank-low") in found and ("threshold", "tank-overflow") not in found
    admin, simulator, sim, report, begin, end = simulate(token_for, "sim-tank-c", "hotel", faults=[fault("pump_runtime", 4)])
    _, found = analysis(admin, sim, end)
    assert ("threshold", "pump-runtime") in found and ("threshold", "tank-overflow") not in found


def test_abnormal_electricity_and_custom_profile_excursion(token_for):
    end = last_local(14, 0, "Asia/Kolkata")
    admin, simulator, sim, report, begin, end = simulate(token_for, "sim-power", "university", end=end, faults=[fault("high_power", 3, factor=3.0)])
    _, found = analysis(admin, sim, end)
    assert ("threshold", "abnormal-energy") in found
    admin, simulator, sim, report, begin, end = simulate(token_for, "sim-cold", "custom", faults=[fault("temperature_excursion", 3, offset_c=8.0)])
    _, found = analysis(admin, sim, end)
    assert ("threshold", "cold-room-warm") in found


def test_sensor_outage_and_calibration_failure_are_reported(token_for):
    admin, simulator, sim, report, begin, end = simulate(token_for, "sim-outage", "hotel", faults=[fault("sensor_outage", 3, 1), fault("calibration_failure", 2)])
    body, found = analysis(admin, sim, end)
    assert ("stale_sensor", None) in found and ("calibration_failed", None) in found
    metrics = {f["metric"] for f in body["findings"] if f["type"] == "stale_sensor"}
    assert "tank_level" in metrics
    rows = admin.get("/v1/devices/%s/observations" % sim.devices[0].id, params=dict(metric="tank_level", start=(end - timedelta(hours=3)).isoformat(),
                                                                                    end=end.isoformat())).json()["observations"]
    assert rows == []   # no readings were produced during the outage, and none were invented


def test_network_interruption_buffers_then_delivers_in_order(token_for):
    admin, simulator, sim, report, begin, end = simulate(token_for, "sim-net", "apartment", hours=12, faults=[fault("network_interruption", 5, 1)])
    assert report["undelivered"] != {}   # still down at the end of the window; nothing was lost, only buffered
    kept = {d.name: len(d.outbox) for d in sim.devices}
    assert all(count > 0 for count in kept.values())
    simulator.run(sim, end, end + timedelta(minutes=5))
    assert all(len(d.outbox) == 0 for d in sim.devices)
    rows = admin.get("/v1/devices/%s/observations" % sim.devices[0].id, params=dict(metric="tank_level", start=begin.isoformat(), end=(end + timedelta(hours=1)).isoformat(), limit=5000)).json()["observations"]
    assert len(rows) == 12 * 12 + 1 and not any("late" in r["flags"] for r in rows)


def test_duplicates_late_resets_and_hostile_requests(token_for):
    faults = [fault("duplicates", 6), fault("out_of_order", 6), fault("counter_reset", 3), fault("malformed", 6), fault("unauthorized", 6)]
    admin, simulator, sim, report, begin, end = simulate(token_for, "sim-chaos", "hotel", hours=12, faults=faults)
    stats = report["devices"].values()
    assert sum(d["duplicate"] for d in stats) > 0 and sum(d["conflict"] for d in stats) == 0
    assert all(p["expected"] == p["actual"] for p in report["probes"]) and len(report["probes"]) == 4
    rows = admin.get("/v1/devices/%s/observations" % sim.devices[0].id, params=dict(metric="water", start=begin.isoformat(), end=end.isoformat(), limit=5000)).json()["observations"]
    assert any("counter_reset" in r["flags"] for r in rows) and any("late" in r["flags"] for r in rows)
    daily = admin.get("/v1/devices/%s/aggregates" % sim.devices[0].id, params=dict(metric="water", resolution="hour", start=(end - timedelta(hours=12)).isoformat(), end=end.isoformat())).json()
    assert sum(b["resets"] for b in daily["buckets"]) == 1
