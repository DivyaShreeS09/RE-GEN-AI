"""Release closure: one alert per low-tank condition without hiding distinct findings, and concise operational logs."""
import logging
from pathlib import Path
from datetime import timedelta

import pytest

from sqlalchemy import delete
from sqlalchemy.orm import Session

from core import monitoring as mon
from core.database import engine
from core.hardware import HwObservation
from core.observability import Streak
from scripts.reference_gateway import Gateway
from tests.facility_fixtures import metric, staff
from tests.intel_fixtures import as_of_time, bulk_history, feed, quarter_hours, site_with
from tests.test_gateway import Link, readings, setup, stored

pytestmark = pytest.mark.usefixtures("bulk_history")


@pytest.fixture(autouse=True)
def no_leftover_worker():
    """Worker heartbeats written here must not make a later test see a live monitoring worker."""
    yield
    with Session(engine) as db:
        db.execute(delete(mon.MonWorker).where(mon.MonWorker.id.like("rc-%")))
        db.commit()


def rule(ident, comparator, value, severity, **extra):
    return dict(id=ident, quantity="tank_level_pct", statistic="latest", comparator=comparator, value=value, severity=severity, **extra)


def tank_alerts(token_for, tenant, level, thresholds):
    client = staff(token_for, tenant)
    as_of = as_of_time()
    site, device, token = site_with(client, [metric("tank", "tank_level_pct", "instant", expected_interval_s=900)],
                                    modules=["water", "hardware"], thresholds=thresholds)
    feed(device, token, "tank", "%", [(t, level if t >= as_of - timedelta(hours=1) else 55.0) for t in quarter_hours(as_of, 2)])
    assert mon.run_site(tenant, site, as_of)["status"] == "done"
    alerts = client.get("/v1/monitoring/alerts", params=dict(site_id=site, status="active")).json()["alerts"]
    return [a for a in alerts if a["type"] in ("threshold", "tank_low_level", "tank_overflow_risk")], (tenant, site, as_of)


def test_a_configured_low_limit_and_the_built_in_signal_are_one_alert(token_for):
    alerts, (tenant, site, as_of) = tank_alerts(token_for, "rc-low", 12.0, [rule("low", "<", 20, "critical")])
    assert [(a["type"], a["severity"]) for a in alerts] == [("threshold", "critical")]
    assert alerts[0]["evidence"]["also_detected"] == ["tank_low_level"]
    again = mon.run_site(tenant, site, as_of + timedelta(minutes=5))
    assert again["opened"] == 0


@pytest.mark.parametrize("level, severity, expected", [(12.0, "info", "warning"), (97.0, "info", "critical")])
def test_merging_never_lowers_severity(token_for, level, severity, expected):
    comparator, limit = ("<", 20) if level < 50 else (">", 90)
    alerts, _ = tank_alerts(token_for, "rc-sev-%d" % level, level, [rule("limit", comparator, limit, severity)])
    assert [(a["type"], a["severity"]) for a in alerts] == [("threshold", expected)]


def test_without_a_configured_limit_the_built_in_signal_stands(token_for):
    alerts, _ = tank_alerts(token_for, "rc-default", 5.0, [])
    assert [a["type"] for a in alerts] == ["tank_low_level"]


def test_a_reading_that_arrives_during_an_evaluation_does_not_raise_a_second_alert(token_for, monkeypatch):
    """Seen in the soak: the limit check found the tank stale, the reading landed, and the built-in signal alerted on its own."""
    client = staff(token_for, "rc-race")
    as_of = as_of_time()
    site, device, token = site_with(client, [metric("tank", "tank_level_pct", "instant", expected_interval_s=900)],
                                    modules=["water", "hardware"], thresholds=[rule("low", "<", 20, "critical")])
    feed(device, token, "tank", "%", [(t, 55.0) for t in quarter_hours(as_of, 2) if t < as_of - timedelta(hours=1)])
    original = mon.water_intelligence

    def reading_lands_first(db, *args):       # written through the evaluation's own session: SQLite allows no second writer here
        at = as_of - timedelta(minutes=1)
        db.add(HwObservation(tenant="rc-race", device_id=device, metric="tank", observed_at=at, received_at=at, value=12.0,
                             raw_value=12.0, raw_unit="%", flags=[], simulated=False))
        db.flush()
        return original(db, *args)

    monkeypatch.setattr(mon, "water_intelligence", reading_lands_first)
    assert mon.run_site("rc-race", site, as_of)["status"] == "done"
    alerts = client.get("/v1/monitoring/alerts", params=dict(site_id=site, status="active")).json()["alerts"]
    assert [a["type"] for a in alerts if a["type"] in ("threshold", "tank_low_level")] == ["threshold"]


def test_distinct_findings_stay_distinct(token_for):
    # Two operator-defined limits stay two alerts.
    alerts, _ = tank_alerts(token_for, "rc-two", 8.0, [rule("low", "<", 20, "warning"), rule("empty", "<", 10, "critical")])
    assert sorted((a["type"], a["severity"]) for a in alerts) == [("threshold", "critical"), ("threshold", "warning")]
    # A pump running against a full tank is a different problem from the full tank itself, and stays.
    client = staff(token_for, "rc-pump")
    as_of = as_of_time()
    site, device, token = site_with(client, [metric("tank", "tank_level_pct", "instant", expected_interval_s=900),
                                             metric("pump", "equipment_state", "state", expected_interval_s=900, max_hold_s=3600, role="pump")],
                                    modules=["water", "hardware"], thresholds=[rule("full", ">", 90, "warning")])
    feed(device, token, "tank", "%", [(t, 97.0) for t in quarter_hours(as_of, 2)])
    feed(device, token, "pump", "state", [(t, 1) for t in quarter_hours(as_of, 2)])
    mon.run_site("rc-pump", site, as_of)
    kinds = [a["type"] for a in client.get("/v1/monitoring/alerts", params=dict(site_id=site, status="active")).json()["alerts"]]
    assert "pump_running_with_full_tank" in kinds and kinds.count("threshold") == 1 and "tank_overflow_risk" not in kinds


def test_a_failed_module_does_not_count_towards_clearing_alerts(token_for, monkeypatch):
    client = staff(token_for, "rc-partial")
    as_of = as_of_time()
    site, device, token = site_with(client, [metric("tank", "tank_level_pct", "instant", expected_interval_s=900)], modules=["water", "energy", "hardware"])
    feed(device, token, "tank", "%", [(t, 5.0) for t in quarter_hours(as_of, 1)])
    mon.run_site("rc-partial", site, as_of)

    def broken(*args, **kwargs):
        raise RuntimeError("synthetic")

    monkeypatch.setattr(mon, "water_intelligence", broken)
    monkeypatch.setattr(mon, "energy_intelligence", lambda *a, **k: dict(status="ok", signals=[]))
    for step in range(1, 6):
        assert mon.run_site("rc-partial", site, as_of + timedelta(minutes=5 * step))["resolved"] == 0
    alerts = client.get("/v1/monitoring/alerts", params=dict(site_id=site, status="active")).json()["alerts"]
    assert "tank_low_level" in [a["type"] for a in alerts]


def test_gateway_logs_retries_and_recovery_concisely_without_the_credential(token_for, tmp_path, caplog):
    admin, device, token = setup(token_for, "rc-log")
    link = Link()
    link.script = ["down"] * 9 + [(429, {"Retry-After": "1"}), (503, {}), (502, {})]
    gateway = Gateway(str(tmp_path / "b.db"), device, token, link, sleep=lambda s: None)
    for reading in readings(10):
        gateway.enqueue(reading)
    with caplog.at_level(logging.INFO, logger="regen.gateway"):
        assert gateway.run_until_delivered() == "delivered"
    assert stored(admin, device) == 10
    lines = [r.getMessage() for r in caplog.records if r.name == "regen.gateway"]
    attempts = [int(line.split("attempt ")[1].split(",")[0]) for line in lines if line.startswith("delivery failed")]
    assert attempts == [1, 2, 4, 8, 10, 11, 12]          # powers of two, and every change of cause
    assert lines[-1] == "delivery recovered after 12 failed attempt(s); backlog 0"
    assert token not in caplog.text and token.split(".")[1] not in caplog.text


def test_gateway_logs_a_rejected_credential_once(token_for, tmp_path, caplog):
    _, device, token = setup(token_for, "rc-401")
    gateway = Gateway(str(tmp_path / "b.db"), device, token + "x", Link(), sleep=lambda s: None)
    gateway.enqueue(readings(1)[0])
    with caplog.at_level(logging.INFO, logger="regen.gateway"):
        assert gateway.flush() == "paused" and gateway.flush() == "paused"
    assert [r.getMessage() for r in caplog.records if r.name == "regen.gateway"] == ["credential rejected (HTTP 401): delivery paused, 1 reading(s) kept"]
    assert token not in caplog.text


def test_repeating_worker_failures_are_summarised_and_recovery_is_reported(caplog):
    log = logging.getLogger("regen.test.streak")
    streak = Streak(log, "cycle")
    with caplog.at_level(logging.INFO, logger=log.name):
        for _ in range(9):
            streak.failed(ValueError("password=hunter2"))
        streak.succeeded()
        streak.succeeded()
    messages = [r.getMessage() for r in caplog.records if r.name == log.name]
    assert len(messages) == 5 and messages[-1].startswith("cycle recovered after 9 failed")
    assert [bool(r.exc_info) for r in caplog.records if r.name == log.name] == [True, False, False, False, False]
    assert not any("hunter2" in m for m in messages)


def test_a_maintenance_pass_is_logged_with_counts(token_for, caplog):
    staff(token_for, "rc-maint")
    mon.cycle._last_slot = None
    with caplog.at_level(logging.INFO, logger="regen.monitoring"):
        mon.cycle("rc-worker")
    line = next(r.getMessage() for r in caplog.records if r.getMessage().startswith("maintenance pass:"))
    assert "failed=0" in line and "rollups_written=" in line and "seconds=" in line


def test_a_long_maintenance_pass_keeps_the_worker_heartbeat_fresh(token_for, monkeypatch):
    admin = staff(token_for, "rc-beat")
    site_with(admin, [metric("tank", "tank_level_pct", "instant", expected_interval_s=900)])
    beats = []
    original = mon.heartbeat
    monkeypatch.setattr(mon, "heartbeat", lambda worker, now, cycle=None, started=None: (beats.append(cycle), original(worker, now, cycle, started)))
    monkeypatch.setattr(mon, "BEAT_EVERY_S", 0)
    mon.cycle._last_slot = None
    mon.cycle("rc-beat-worker")
    assert beats.count(None) >= 1 and beats[-1] is not None          # progress beats during the pass, then the cycle summary


def test_release_images_cannot_exhaust_the_process_limit():
    """Measured: without these, four API processes on a 24-core host hit 256 threads and answered 500 'can't start new thread'."""
    root = Path(__file__).resolve().parents[2]
    dockerfile = (root / "backend" / "Dockerfile").read_text(encoding="utf-8")
    assert "OPENBLAS_NUM_THREADS=1" in dockerfile and "OMP_NUM_THREADS=1" in dockerfile
    backend = (root / "compose.release.yaml").read_text(encoding="utf-8").split("\n  backend:\n")[1].split("\n  frontend:\n")[0]
    assert "pids_limit: ${REGEN_API_PIDS_LIMIT:-512}" in backend
    assert "max_connections=200" in (root / "compose.release.yaml").read_text(encoding="utf-8")      # measured peak 82 of 100
