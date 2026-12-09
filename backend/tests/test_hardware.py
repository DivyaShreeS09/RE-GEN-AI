from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from main import app
from tests.facility_fixtures import calibrate, hour_floor, make_device, make_site, metric, obs, push, staff

UTC = timezone.utc
WATER = metric("water", "water_volume", "counter", expected_interval_s=900, counter_max=100000)


def water_device(token_for, tenant, calibrated=True, **cfg):
    client = staff(token_for, tenant)
    site = make_site(client, **cfg)
    device, token = make_device(client, site, [WATER, metric("tank", "tank_level_pct", "instant", expected_interval_s=300),
                                               metric("pump", "equipment_state", "state", expected_interval_s=300, max_hold_s=3600),
                                               metric("temp", "temperature", "instant")])
    if calibrated:
        calibrate(client, device)
    return client, site, device, token


def auth(token):
    return {"Authorization": "Bearer " + token}


# ----------------------------------------------------------------------- provisioning
def test_enrollment_is_single_use_and_lockable(token_for):
    client = staff(token_for, "prov")
    site = make_site(client)
    created = client.post("/v1/devices", json=dict(name="d", site_id=site, metrics=[WATER])).json()
    anonymous = TestClient(app)
    body = dict(device_id=created["id"], enrollment_code=created["enrollment_code"])
    assert anonymous.post("/v1/provision", json=dict(body, enrollment_code="x" * 32)).status_code == 401
    first = anonymous.post("/v1/provision", json=body)
    assert first.status_code == 200 and first.json()["device_token"].startswith("rgd_" + created["id"] + ".")
    assert anonymous.post("/v1/provision", json=body).status_code == 401
    locked = client.post("/v1/devices", json=dict(name="e", site_id=site, metrics=[WATER])).json()
    for _ in range(5):
        anonymous.post("/v1/provision", json=dict(device_id=locked["id"], enrollment_code="y" * 32))
    assert anonymous.post("/v1/provision", json=dict(device_id=locked["id"], enrollment_code=locked["enrollment_code"])).status_code == 401
    assert client.post("/v1/devices/%s/enrollment" % locked["id"]).status_code == 200


def test_rotation_grace_and_revocation(token_for):
    client, site, device, token = water_device(token_for, "rotate")
    sample = [obs("tank", datetime.now(UTC), 50.0, "%")]
    assert push(device, token, sample).status_code == 200
    rotated = client.post("/v1/devices/%s/rotate" % device, json=dict(grace_seconds=0)).json()["device_token"]
    assert push(device, token, sample).status_code == 401
    assert push(device, rotated, sample).status_code == 200
    graceful = client.post("/v1/devices/%s/rotate" % device, json=dict(grace_seconds=60)).json()["device_token"]
    assert push(device, rotated, sample).status_code == 200 and push(device, graceful, sample).status_code == 200
    assert client.post("/v1/devices/%s/revoke" % device, json=dict(reason="stolen fixture")).status_code == 200
    assert push(device, graceful, sample).status_code == 401 and push(device, rotated, sample).status_code == 401
    assert TestClient(app).post("/v1/devices/%s/heartbeat" % device, headers=auth(graceful),
                                json=dict(sent_at=datetime.now(UTC).isoformat())).status_code == 401
    assert client.get("/v1/devices/%s/health" % device).json()["status"] == "revoked"


def test_credentials_are_bound_to_one_device_and_tenant(token_for):
    client, _, device_a, token_a = water_device(token_for, "bind-a")
    other, _, device_b, token_b = water_device(token_for, "bind-b")
    sample = [obs("tank", datetime.now(UTC), 50.0, "%")]
    assert push(device_a, token_b, sample).status_code == 401
    assert push(device_a, "", sample).status_code == 401
    assert push(device_a, token_a + "x", sample).status_code == 401
    assert push("0" * 32, token_a, sample).status_code == 401
    assert other.get("/v1/devices/%s/health" % device_a).status_code == 404
    assert other.post("/v1/devices/%s/revoke" % device_a, json=dict(reason="no")).status_code == 404
    assert other.post("/v1/devices/%s/rotate" % device_a, json={}).status_code == 404
    assert other.post("/v1/devices/%s/calibrations" % device_a, json={}).status_code in (404, 422)
    assert [d["id"] for d in other.get("/v1/devices").json()] == [device_b]
    viewer = staff(token_for, "bind-a", "viewer")
    assert viewer.post("/v1/devices/%s/revoke" % device_a, json=dict(reason="no")).status_code == 403
    assert client.get("/v1/devices/%s/observations" % device_a, params=dict(metric="tank")).status_code == 200


def test_device_placement_is_validated_within_tenant_and_site(token_for):
    a, b = staff(token_for, "place-a"), staff(token_for, "place-b")
    site_a, site_b = make_site(a), make_site(b)
    zone_b = b.post("/v1/sites/%s/zones" % site_b, json=dict(name="Z")).json()["id"]
    assert a.post("/v1/devices", json=dict(name="d", site_id=site_b, metrics=[WATER])).status_code == 404
    assert a.post("/v1/devices", json=dict(name="d", site_id=site_a, zone_id=zone_b, metrics=[WATER])).status_code == 404
    assert a.post("/v1/devices", json=dict(name="d", site_id=site_a, asset_id="0" * 32, metrics=[WATER])).status_code == 404
    bad = [dict(WATER, kind="instant"), dict(WATER, counter_max=-1), metric("c", "custom", "instant"), metric("s", "equipment_state", "counter")]
    for metrics in bad:
        assert a.post("/v1/devices", json=dict(name="d", site_id=site_a, metrics=[metrics])).status_code == 422
    assert a.post("/v1/devices", json=dict(name="d", site_id=site_a, metrics=[WATER, WATER])).status_code == 422


def test_hierarchy_contains_assets_and_devices(token_for):
    client = staff(token_for, "tree")
    site = make_site(client)
    zone = client.post("/v1/sites/%s/zones" % site, json=dict(name="Plant room")).json()["id"]
    asset = client.post("/v1/sites/%s/assets" % site, json=dict(name="Pump", asset_type="pump", zone_id=zone)).json()["id"]
    device, _ = make_device(client, site, [WATER], asset_id=asset, zone_id=zone)
    tree = client.get("/v1/sites/%s/hierarchy" % site).json()
    assert tree["zones"][0]["assets"][0]["devices"][0]["id"] == device


# --------------------------------------------------------------------------- simulated
def test_simulated_and_real_data_never_mix(token_for, monkeypatch):
    client = staff(token_for, "sim-iso")
    real, simulated = make_site(client, "Real"), make_site(client, "Sim", origin="simulated")
    assert client.post("/v1/devices", json=dict(name="d", site_id=real, metrics=[WATER], simulated=True)).status_code == 422
    assert client.post("/v1/devices", json=dict(name="d", site_id=simulated, metrics=[WATER])).status_code == 422
    device, token = make_device(client, simulated, [WATER], simulated=True)
    assert push(device, token, [obs("water", datetime.now(UTC), 5, "L")]).json()["results"][0]["flags"].count("simulated") == 1
    rows = client.get("/v1/devices/%s/observations" % device, params=dict(metric="water")).json()["observations"]
    assert rows[0]["data_origin"] == "simulated"
    assert client.get("/v1/sites/%s/analysis" % simulated).json()["data_origin"] == "simulated"
    monkeypatch.setenv("REGEN_ENV", "production")
    secure = TestClient(app, base_url="https://testserver", headers=dict(client.headers))
    assert secure.post("/v1/devices", json=dict(name="d", site_id=simulated, metrics=[WATER], simulated=True)).status_code == 403


# ---------------------------------------------------------------------------- ingestion
def test_normalization_idempotency_conflicts_and_rejections(token_for):
    client, site, device, token = water_device(token_for, "ingest")
    now = datetime.now(UTC)
    t = now - timedelta(minutes=10)
    batch = [obs("water", t, 2, "m3"), obs("tank", t, 40.0, "%"), obs("temp", t, 77.0, "degF"), obs("pump", t, True, "state"),
             obs("water", t, 2000, "L"), obs("water", t, 3, "m3"),
             obs("water", now + timedelta(minutes=10), 1, "L"), obs("water", now - timedelta(days=400), 1, "L"),
             obs("tank", t + timedelta(seconds=1), 101.0, "%"), obs("ghost", t, 1, "L"), obs("water", t + timedelta(seconds=2), 1, "gallons"),
             obs("pump", t + timedelta(seconds=3), 2, "state"), obs("water", t + timedelta(seconds=4), 200000, "L")]
    body = push(device, token, batch).json()
    assert [r["status"] for r in body["results"]] == ["accepted"] * 4 + ["duplicate", "conflict"] + ["rejected"] * 7
    assert [r["reason"] for r in body["results"][6:]] == ["future_timestamp", "timestamp_too_old", "out_of_range", "unknown_metric",
                                                          "unsupported_unit_or_value", "unsupported_unit_or_value", "out_of_range"]
    stored = {o["metric"]: o for m in ("water", "temp") for o in client.get("/v1/devices/%s/observations" % device, params=dict(metric=m)).json()["observations"]}
    assert stored["water"]["value"] == 2000 and stored["water"]["raw_unit"] == "m3" and "conflicting_resend" in stored["water"]["flags"]
    assert abs(stored["temp"]["value"] - 25.0) < 1e-9
    assert body["accepted"] == 4 and body["duplicate"] == 1 and body["conflict"] == 1 and body["rejected"] == 7


def test_batch_replay_and_reuse(token_for):
    client, site, device, token = water_device(token_for, "replay")
    t = datetime.now(UTC) - timedelta(minutes=5)
    batch = [obs("tank", t, 55.0, "%")]
    first = push(device, token, batch, batch_id="replay-batch-1").json()
    again = push(device, token, batch, batch_id="replay-batch-1").json()
    assert first["accepted"] == 1 and again["replayed"] is True and again["accepted"] == 1
    assert push(device, token, [obs("tank", t, 56.0, "%")], batch_id="replay-batch-1").status_code == 409
    assert len(client.get("/v1/devices/%s/observations" % device, params=dict(metric="tank")).json()["observations"]) == 1
    assert push(device, token, batch, batch_id="replay-batch-2").json()["duplicate"] == 1


def test_malformed_and_unbounded_requests_rejected(token_for):
    client, site, device, token = water_device(token_for, "bounds")
    t = datetime.now(UTC) - timedelta(minutes=5)
    assert push(device, token, []).status_code == 422
    assert push(device, token, [obs("tank", t, 1.0, "%")] * 501).status_code == 422
    assert push(device, token, [dict(metric="tank", observed_at="2026-01-01T00:00:00", value=1, unit="%")]).status_code == 422  # naive time
    assert push(device, token, [dict(metric="tank", observed_at=t.isoformat(), value="NaN", unit="%")]).status_code == 422
    assert push(device, token, [dict(metric="tank", observed_at=t.isoformat(), value=1, unit="%", extra=1)]).status_code == 422
    raw = TestClient(app).post("/v1/devices/%s/telemetry" % device, headers=auth(token), content=b"{not json")
    assert raw.status_code == 422
    oversize = TestClient(app).post("/v1/devices/%s/telemetry" % device, headers=auth(token), content=b" " * (300 * 1024))
    assert oversize.status_code == 413


def test_rate_limit(token_for, monkeypatch):
    client, site, device, token = water_device(token_for, "limits")
    monkeypatch.setenv("REGEN_DEVICE_REQUESTS_PER_MIN", "3")
    sample = [obs("tank", datetime.now(UTC) - timedelta(minutes=1), 5.0, "%")]
    codes = [push(device, token, sample).status_code for _ in range(5)]
    assert codes[:3] == [200] * 3 and codes[3:] == [429, 429]
    monkeypatch.setenv("REGEN_DEVICE_REQUESTS_PER_MIN", "100")
    monkeypatch.setenv("REGEN_DEVICE_OBSERVATIONS_PER_MIN", "2")
    assert push(device, token, sample * 3).status_code == 429


def test_out_of_order_clock_drift_and_calibration_flags(token_for):
    client, site, device, token = water_device(token_for, "flags", calibrated=False)
    now = datetime.now(UTC)
    first = push(device, token, [obs("tank", now - timedelta(minutes=10), 50.0, "%")]).json()
    assert first["results"][0]["flags"] == ["uncalibrated"]
    calibrate(client, device)
    late = push(device, token, [obs("tank", now - timedelta(minutes=5), 51.0, "%"), obs("tank", now - timedelta(minutes=8), 50.5, "%")]).json()
    assert "late" not in late["results"][0].get("flags", [])
    assert "late" in late["results"][1]["flags"]
    drifted = push(device, token, [obs("tank", now - timedelta(minutes=1), 52.0, "%")], sent_at=now - timedelta(hours=2)).json()
    assert "clock_drift" in drifted["results"][0]["flags"] and abs(drifted["clock_drift_seconds"] + 7200) < 5
    assert client.get("/v1/devices/%s/health" % device).json()["clock_drift_seconds"] < -7000
    calibrate(client, device, status="fail", metric="tank")
    failed = push(device, token, [obs("tank", now - timedelta(seconds=30), 52.0, "%")]).json()
    assert "calibration_failed" in failed["results"][0]["flags"]
    expired = client.post("/v1/devices/%s/calibrations" % device, json=dict(
        performed_at=(now - timedelta(days=30)).isoformat(), valid_until=(now - timedelta(days=1)).isoformat(), status="pass", reference="old"))
    assert expired.status_code == 201
    assert client.post("/v1/devices/%s/calibrations" % device, json=dict(
        performed_at=(now + timedelta(days=1)).isoformat(), valid_until=(now + timedelta(days=2)).isoformat(), status="pass", reference="x")).status_code == 422


def test_counter_reset_and_rollover_aggregate_correctly(token_for):
    client, site, device, token = water_device(token_for, "counters", timezone="UTC")
    start = hour_floor() - timedelta(hours=3)
    values = [100, 110, 120, 5, 15, 99995, 99999, 3, 13]  # reset 120 -> 5, then a rollover at 100000
    batch = [obs("water", start + timedelta(minutes=15 * i), v, "L") for i, v in enumerate(values)]
    results = push(device, token, batch).json()["results"]
    assert results[3]["flags"].count("counter_reset") == 1
    assert "rollover" in results[7]["flags"]
    rows = client.get("/v1/devices/%s/aggregates" % device, params=dict(metric="water", resolution="hour",
                                                                          start=start.isoformat(), end=(start + timedelta(hours=3)).isoformat())).json()
    total = sum(b["total"] for b in rows["buckets"])
    # 10 + 10 + 5 (reset) + 10 + 99980 (jump) + 4 + (100000-99999+3) + 10
    assert total == 10 + 10 + 5 + 10 + 99980 + 4 + 4 + 10
    assert sum(b["resets"] for b in rows["buckets"]) == 1


# ----------------------------------------------------------------- range and aggregation
def local_midnight(days_ago, zone="Asia/Kolkata"):
    z = ZoneInfo(zone)
    day = (datetime.now(z) - timedelta(days=days_ago)).replace(hour=0, minute=0, second=0, microsecond=0)
    return day.astimezone(UTC)


def load_counter(device, token, start, intervals, step=1.0, base=1000.0, every=900):
    sent = 0
    while sent < intervals:
        chunk = range(sent, min(sent + 500, intervals))
        batch = [obs("water", start + timedelta(seconds=every * i), base + step * i, "L") for i in chunk]
        assert push(device, token, batch).json()["rejected"] == 0
        sent += len(chunk)


def test_long_history_is_queryable_beyond_500_observations(token_for):
    client, site, device, token = water_device(token_for, "history")
    start = local_midnight(8)
    load_counter(device, token, start, 600)   # more than the legacy 500-observation window
    page = client.get("/v1/devices/%s/observations" % device, params=dict(
        metric="water", start=start.isoformat(), end=(start + timedelta(days=7)).isoformat(), limit=100)).json()
    seen, cursor = len(page["observations"]), page["next_cursor"]
    while cursor:
        page = client.get("/v1/devices/%s/observations" % device, params=dict(
            metric="water", start=start.isoformat(), end=(start + timedelta(days=7)).isoformat(), limit=100, cursor=cursor)).json()
        seen += len(page["observations"])
        cursor = page["next_cursor"]
    assert seen == 600
    csv = client.get("/v1/devices/%s/export.csv" % device, params=dict(metric="water", start=start.isoformat(), end=(start + timedelta(days=7)).isoformat()))
    assert csv.text.count("\n") == seen + 1
    assert client.get("/v1/devices/%s/observations" % device, params=dict(metric="water", start="2026-02-01T00:00:00Z", end="2024-01-01T00:00:00Z")).status_code == 422


def test_hour_day_month_aggregation_in_site_timezone(token_for):
    client, site, device, token = water_device(token_for, "aggregate")
    midnight = local_midnight(3)
    load_counter(device, token, midnight - timedelta(minutes=15), 2 * 96 + 2, step=2.0)
    day = client.get("/v1/devices/%s/aggregates" % device, params=dict(
        metric="water", resolution="day", start=midnight.isoformat(), end=(midnight + timedelta(days=2)).isoformat())).json()
    assert day["timezone"] == "Asia/Kolkata" and [b["total"] for b in day["buckets"]] == [96 * 2.0, 96 * 2.0]
    assert day["buckets"][0]["start"].endswith("+05:30") and day["buckets"][0]["coverage"] == 1.0
    hour = client.get("/v1/devices/%s/aggregates" % device, params=dict(
        metric="water", resolution="hour", start=midnight.isoformat(), end=(midnight + timedelta(hours=3)).isoformat())).json()
    assert [b["total"] for b in hour["buckets"]] == [8.0] * 3 and hour["buckets"][1]["start"][11:16] == "01:00"
    month = client.get("/v1/devices/%s/aggregates" % device, params=dict(
        metric="water", resolution="month", start=(midnight - timedelta(days=40)).isoformat(), end=(midnight + timedelta(days=2)).isoformat())).json()
    # 193 quarter-hour intervals were measured; the one ending at the first midnight belongs to the day before it.
    assert round(sum(b["total"] for b in month["buckets"]), 6) == (2 * 96 + 1) * 2.0 and all(b["partial"] for b in month["buckets"])
    assert client.get("/v1/devices/%s/aggregates" % device, params=dict(
        metric="water", resolution="hour", start=(midnight - timedelta(days=60)).isoformat(), end=midnight.isoformat())).status_code == 422


def test_instant_and_state_aggregation_and_gaps(token_for):
    client, site, device, token = water_device(token_for, "states", timezone="UTC")
    start = hour_floor() - timedelta(hours=2)
    batch = [obs("tank", start + timedelta(minutes=5 * i), 10.0 + i, "%") for i in range(12)]
    # pump on for 30 minutes of the first hour, then silent (gap)
    batch += [obs("pump", start, 1, "state"), obs("pump", start + timedelta(minutes=30), 0, "state"), obs("pump", start + timedelta(minutes=55), 1, "state")]
    push(device, token, batch)
    params = dict(resolution="hour", start=start.isoformat(), end=(start + timedelta(hours=1)).isoformat())
    tank = client.get("/v1/devices/%s/aggregates" % device, params=dict(params, metric="tank")).json()["buckets"][0]
    assert tank["minimum"] == 10.0 and tank["maximum"] == 21.0 and tank["average"] == 15.5 and tank["observations"] == 12 and tank["coverage"] == 1.0
    pump = client.get("/v1/devices/%s/aggregates" % device, params=dict(params, metric="pump")).json()["buckets"][0]
    assert pump["on_seconds"] == 1800 + 300  # 30 min on, then on from :55 until the hour ends
    second = client.get("/v1/devices/%s/aggregates" % device, params=dict(
        resolution="hour", metric="tank", start=(start + timedelta(hours=1)).isoformat(), end=(start + timedelta(hours=2)).isoformat())).json()["buckets"]
    assert second == [] or second[0]["observations"] == 0


def test_out_of_order_arrival_changes_aggregates_correctly(token_for):
    client, site, device, token = water_device(token_for, "late", timezone="UTC")
    start = hour_floor() - timedelta(hours=2)
    push(device, token, [obs("water", start, 0, "L"), obs("water", start + timedelta(minutes=30), 60, "L")])
    params = dict(metric="water", resolution="hour", start=start.isoformat(), end=(start + timedelta(hours=1)).isoformat())
    assert client.get("/v1/devices/%s/aggregates" % device, params=params).json()["buckets"][0]["total"] == 60
    late = push(device, token, [obs("water", start + timedelta(minutes=15), 20, "L")]).json()
    assert "late" in late["results"][0]["flags"]
    bucket = client.get("/v1/devices/%s/aggregates" % device, params=params).json()["buckets"][0]
    assert bucket["total"] == 60 and "late" in bucket["flags"]


# ---------------------------------------------------------------- rollups and retention
def test_rollups_retention_and_late_invalidation(token_for):
    client, site, device, token = water_device(token_for, "retain")
    start = hour_floor() - timedelta(days=3)
    load_counter(device, token, start, 12 * 4, step=1.0)  # 12 hours of data three days ago
    cfg = client.get("/v1/sites/%s" % site).json()["config"]
    cfg["policies"] = dict(raw_retention_days=2, rollup_retention_days=30, require_staff_approval=True, allow_cloud_ai=False)
    assert client.post("/v1/sites/%s/config" % site, json=dict(expected_version=1, comment="Short retention", config=cfg)).status_code == 200
    params = dict(metric="water", resolution="day", start=(start - timedelta(days=1)).isoformat(), end=(start + timedelta(days=1)).isoformat())
    before = client.get("/v1/devices/%s/aggregates" % device, params=params).json()["buckets"]
    from core.hardware import run_maintenance, HwObservation, HwRollup
    from core.database import engine
    from sqlalchemy import func, select
    from sqlalchemy.orm import Session
    first = run_maintenance("retain")
    assert first["rollups_written"] > 0 and first["raw_deleted"] >= 48
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(HwObservation).where(HwObservation.device_id == device)) == 0
    after = client.get("/v1/devices/%s/aggregates" % device, params=params).json()["buckets"]
    assert [b["total"] for b in after] == [b["total"] for b in before]
    assert client.get("/v1/devices/%s/observations" % device, params=dict(metric="water", start=start.isoformat(), end=(start + timedelta(days=1)).isoformat())
                      ).json()["observations"] == []
    assert run_maintenance("retain")["rollups_written"] == 0
    other = run_maintenance("someone-else")
    assert other == dict(rollups_written=0, raw_deleted=0, rollups_deleted=0)
    # Observations older than the policy are rejected, never silently accepted after raw data was deleted.
    assert push(device, token, [obs("water", start, 5, "L")]).json()["results"][0]["reason"] == "timestamp_too_old"
    assert client.post("/v1/maintenance/run").status_code == 200
    assert staff(token_for, "retain", "viewer").post("/v1/maintenance/run").status_code == 403


def test_late_observation_drops_cached_rollup(token_for):
    client, site, device, token = water_device(token_for, "invalidate", timezone="UTC")
    start = hour_floor() - timedelta(hours=5)
    push(device, token, [obs("water", start, 0, "L"), obs("water", start + timedelta(minutes=30), 60, "L"),
                         obs("water", start + timedelta(hours=1), 80, "L")])
    from core.hardware import run_maintenance, HwRollup
    from core.database import engine
    from sqlalchemy import func, select
    from sqlalchemy.orm import Session
    run_maintenance("invalidate")
    push(device, token, [obs("water", start + timedelta(minutes=45), 70, "L")])
    with Session(engine) as db:
        buckets = {r.bucket.replace(tzinfo=UTC) for r in db.scalars(select(HwRollup).where(HwRollup.device_id == device))}
    assert start + timedelta(minutes=45) not in buckets and start + timedelta(hours=1) not in buckets
    run_maintenance("invalidate")
    params = dict(metric="water", resolution="hour", start=start.isoformat(), end=(start + timedelta(hours=2)).isoformat())
    assert [b["total"] for b in client.get("/v1/devices/%s/aggregates" % device, params=params).json()["buckets"]] == [80]   # 0 -> 80 L, all consumed within the first hour


# ---------------------------------------------------------------------------- analysis
def test_configured_thresholds_detect_tank_pump_energy_and_leak_patterns(token_for):
    client = staff(token_for, "analysis")
    thresholds = [dict(id="overflow", quantity="tank_level_pct", comparator=">=", value=95, severity="critical"),
                  dict(id="low", quantity="tank_level_pct", comparator="<=", value=10, severity="warning"),
                  dict(id="pump-runtime", quantity="equipment_state", statistic="hourly_on_seconds", comparator=">", value=2700),
                  dict(id="load", quantity="electricity_energy", statistic="hourly_delta", comparator=">", value=30),
                  dict(id="night-flow", quantity="water_volume", statistic="min_hourly_delta", comparator=">", value=1, window_hours=3, outside_schedule=True)]
    schedules = [dict(name="Day", days=["mon", "tue", "wed", "thu", "fri", "sat", "sun"], start="06:00", end="22:00")]
    site = make_site(client, thresholds=thresholds, schedules=schedules, timezone="UTC")
    device, token = make_device(client, site, [metric("level", "tank_level_pct", "instant", expected_interval_s=300),
                                               metric("pump", "equipment_state", "state", expected_interval_s=300),
                                               metric("kwh", "electricity_energy", "counter", expected_interval_s=900),
                                               metric("flow", "water_volume", "counter", expected_interval_s=900)])
    calibrate(client, device)
    now = (datetime.now(UTC) - timedelta(days=1)).replace(hour=3, minute=20, second=0, microsecond=0)      # yesterday, so that 12:00 below is never in the future
    top = now.replace(minute=0)
    batch = [obs("level", now - timedelta(minutes=1), 97.0, "%")]
    batch += [obs("pump", top - timedelta(hours=1) + timedelta(minutes=5 * i), 1, "state") for i in range(12)]
    batch += [obs("kwh", top - timedelta(hours=1) + timedelta(minutes=15 * i), 12 * i, "kWh") for i in range(5)]
    batch += [obs("flow", top - timedelta(hours=3, minutes=15) + timedelta(minutes=15 * i), 5 * i, "L") for i in range(16)]
    assert push(device, token, batch).json()["rejected"] == 0
    found = client.get("/v1/sites/%s/analysis" % site, params=dict(as_of=now.isoformat())).json()
    ids = {f["threshold_id"] for f in found["findings"] if f["type"] == "threshold"}
    assert ids == {"overflow", "pump-runtime", "load", "night-flow"}
    assert all(f["data_origin"] == "real" for f in found["findings"])
    assert "not confirmed faults" in found["note"]
    daytime = now.replace(hour=12)
    assert not [f for f in client.get("/v1/sites/%s/analysis" % site, params=dict(as_of=daytime.isoformat())).json()["findings"]
                if f.get("threshold_id") == "night-flow"]
    assert client.get("/v1/sites/%s/analysis" % site, params=dict(as_of="2999-01-01T00:00:00Z")).status_code == 422


def test_stale_sensor_and_missing_calibration_findings(token_for):
    client, site, device, token = water_device(token_for, "stale", calibrated=False)
    push(device, token, [obs("tank", datetime.now(UTC) - timedelta(hours=2), 50.0, "%")])
    kinds = {(f["type"], f["metric"]) for f in client.get("/v1/sites/%s/analysis" % site).json()["findings"]}
    assert ("stale_sensor", "tank") in kinds and ("uncalibrated", "tank") in kinds
    health = client.get("/v1/devices/%s/health" % device).json()
    assert health["status"] == "online" and {m["key"]: m["stale"] for m in health["metrics"]}["tank"] is True


def test_heartbeat_updates_health(token_for):
    client, site, device, token = water_device(token_for, "beat")
    assert client.get("/v1/devices/%s/health" % device).json()["status"] == "never_seen"
    body = TestClient(app).post("/v1/devices/%s/heartbeat" % device, headers=auth(token), json=dict(
        sent_at=datetime.now(UTC).isoformat(), firmware="fixture-1.0", uptime_s=10, backlog=3)).json()
    assert body["clock_ok"] is True
    health = client.get("/v1/devices/%s/health" % device).json()
    assert health["status"] == "online" and health["heartbeat"]["backlog"] == 3
    assert client.get("/v1/interface").status_code in (200, 401)


def test_tenant_cannot_read_other_telemetry(token_for):
    client, site, device, token = water_device(token_for, "tele-a")
    other = staff(token_for, "tele-b")
    push(device, token, [obs("tank", datetime.now(UTC) - timedelta(minutes=1), 50.0, "%")])
    for path in ("/v1/devices/%s/observations" % device, "/v1/devices/%s/aggregates" % device, "/v1/devices/%s/export.csv" % device):
        params = dict(metric="tank", resolution="hour", start="2026-01-01T00:00:00Z", end="2026-01-02T00:00:00Z")
        assert other.get(path, params=params).status_code == 404
    assert other.get("/v1/sites/%s/analysis" % site).status_code == 404


def test_legacy_meter_analysis_is_not_limited_to_the_latest_500_observations(token_for):
    client = staff(token_for, "legacy-window")
    first = datetime.now(UTC) - timedelta(hours=72)
    config = dict(metric="water_counter", zone_id="fixture-room", calibration_ref="fixture", interval_seconds=300,
                  calibration_due=(datetime.now(UTC) + timedelta(days=1)).isoformat())
    device = client.post("/devices", json=config).json()
    path, headers = "/devices/" + device["id"], {"Authorization": "Bearer " + device["device_token"]}
    for chunk in range(2):
        batch = [dict(timestamp=(first + timedelta(minutes=5 * (chunk * 400 + i))).isoformat(), unit="L", value=float(chunk * 400 + i))
                 for i in range(400)]
        assert client.post(path + "/telemetry", json=batch, headers=headers).json()["inserted"] == 400
    data = client.get(path + "/observations").json()
    assert data["analysed_observations"] == 800 and len(data["readings"]) == 500
    assert len(client.get(path + "/observations", params=dict(limit=5)).json()["readings"]) == 5
    assert client.get(path + "/observations", params=dict(limit=5001)).status_code == 422
