"""Persistent monitoring: dedup, hysteresis, cooldown, escalation, acknowledgement, retryable delivery, worker health."""
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from core import monitoring as mon
from core.database import engine
from tests.facility_fixtures import make_site, metric, staff
from tests.intel_fixtures import as_of_time, bulk_history, counter, feed, is_open, site_with

pytestmark = pytest.mark.usefixtures("bulk_history")
UTC = timezone.utc


def hit(key="intel:x", severity="warning", source="intelligence", **extra):
    return {key: dict(source=source, type="synthetic", severity=severity, title="Synthetic detection", evidence=dict(value=1), data_origin="real",
                      device_id=None, **extra)}


def bare_site(client, name="Bare monitored site"):
    site = make_site(client, name=name, facility_type="custom", timezone="UTC")
    return site


def reconcile(tenant, site_id, now, found, evaluated=("intelligence", "analysis", "health"), **schedule):
    with Session(engine) as db:
        from core.facility import Site
        site = db.get(Site, site_id)
        sched = mon.ensure_schedule(db, site)
        for k, v in schedule.items():
            setattr(sched, k, v)
        counts = mon.reconcile(db, site, sched, now, found, set(evaluated))
        db.commit()
        return counts


def alert_of(tenant, site_id, key="intel:x"):
    with Session(engine) as db:
        a = db.scalar(select(mon.MonAlert).where(mon.MonAlert.tenant == tenant, mon.MonAlert.site_id == site_id, mon.MonAlert.dedup_key == key))
        db.expunge(a)
        return a


def test_dedup_hysteresis_cooldown_reopen_and_severity(token_for):
    client = staff(token_for, "mon-life")
    site = bare_site(client)
    t0 = datetime.now(UTC)
    assert reconcile("mon-life", site, t0, hit())["opened"] == 1
    assert reconcile("mon-life", site, t0 + timedelta(minutes=5), hit())["opened"] == 0
    a = alert_of("mon-life", site)
    assert a.occurrences == 2 and a.status == "open"
    reconcile("mon-life", site, t0 + timedelta(minutes=10), hit(severity="critical"))
    assert alert_of("mon-life", site).severity == "critical"
    # hysteresis: two clean evaluations do not clear (clear_after=3); a repeat detection resets the streak
    for i in (15, 20):
        reconcile("mon-life", site, t0 + timedelta(minutes=i), {})
    assert alert_of("mon-life", site).status == "open" and alert_of("mon-life", site).clear_streak == 2
    reconcile("mon-life", site, t0 + timedelta(minutes=25), hit(severity="critical"))
    assert alert_of("mon-life", site).clear_streak == 0
    for i in (30, 35, 40):
        counts = reconcile("mon-life", site, t0 + timedelta(minutes=i), {})
    assert counts["resolved"] == 1 and alert_of("mon-life", site).status == "resolved"
    # cooldown: a new detection inside the cooldown is suppressed, afterwards the same row reopens
    assert reconcile("mon-life", site, t0 + timedelta(minutes=45), hit())["suppressed"] == 1
    assert alert_of("mon-life", site).status == "resolved" and alert_of("mon-life", site).suppressed == 1
    assert reconcile("mon-life", site, t0 + timedelta(hours=2), hit())["updated"] == 1
    a = alert_of("mon-life", site)
    assert a.status == "open" and a.reopened == 1
    with Session(engine) as db:
        assert db.scalar(select(mon.func.count()).select_from(mon.MonAlert).where(mon.MonAlert.tenant == "mon-life")) == 1


def test_alerts_whose_source_could_not_be_evaluated_are_not_cleared(token_for):
    client = staff(token_for, "mon-keep")
    site = bare_site(client)
    now = datetime.now(UTC)
    reconcile("mon-keep", site, now, hit())
    for i in range(1, 6):
        reconcile("mon-keep", site, now + timedelta(minutes=i), {}, evaluated=("analysis",))
    assert alert_of("mon-keep", site).status == "open"


def test_unacknowledged_alerts_escalate_then_stop_at_the_limit(token_for):
    client = staff(token_for, "mon-esc")
    site = bare_site(client)
    t0 = datetime.now(UTC)
    reconcile("mon-esc", site, t0, hit(severity="critical"), escalate_critical_s=900)
    assert reconcile("mon-esc", site, t0 + timedelta(minutes=10), hit(severity="critical"))["escalated"] == 0
    assert reconcile("mon-esc", site, t0 + timedelta(minutes=16), hit(severity="critical"))["escalated"] == 1
    assert reconcile("mon-esc", site, t0 + timedelta(minutes=40), hit(severity="critical"))["escalated"] == 1
    assert reconcile("mon-esc", site, t0 + timedelta(hours=5), hit(severity="critical"))["escalated"] == 0
    assert alert_of("mon-esc", site).escalation_level == mon.MAX_ESCALATION
    with Session(engine) as db:
        kinds = [n.kind for n in db.scalars(select(mon.MonNotification).where(mon.MonNotification.tenant == "mon-esc", mon.MonNotification.channel_id == "inapp"))]
    assert kinds.count("escalated") == 2 and kinds.count("opened") == 1


def scenario(token_for, tenant):
    client = staff(token_for, tenant)
    as_of = as_of_time()
    site, device, token = site_with(client, [
        metric("water", "water_volume", "counter", expected_interval_s=900),
        metric("tank", "tank_level_pct", "instant", expected_interval_s=900)])
    leak_from = as_of - timedelta(hours=5)
    feed(device, token, "water", "L", counter(as_of, 21, lambda t: (400 if is_open(t) else 20) + (150 if t >= leak_from and not is_open(t) else 0)))
    from tests.intel_fixtures import quarter_hours
    feed(device, token, "tank", "%", [(t, 97.0 if t >= as_of - timedelta(hours=1) else 55.0) for t in quarter_hours(as_of, 21)])
    return client, site, device, as_of


def test_evaluation_creates_alerts_and_inapp_notifications_without_any_ai(token_for):
    client, site, device, as_of = scenario(token_for, "mon-eval")
    result = mon.run_site("mon-eval", site, as_of)
    assert result["status"] == "done" and result["opened"] >= 2
    alerts = client.get("/v1/monitoring/alerts", params=dict(site_id=site, status="active")).json()["alerts"]
    kinds = {a["type"] for a in alerts}
    assert {"tank_overflow_risk", "water_continuous_off_hours_flow"} <= kinds
    overflow = next(a for a in alerts if a["type"] == "tank_overflow_risk")
    assert overflow["severity"] == "critical" and overflow["data_origin"] == "real" and "not a confirmed fault" in overflow["note"]
    inbox = client.get("/v1/monitoring/notifications", params=dict(unread=True)).json()
    assert inbox["unread"] >= 2 and all(n["kind"] == "opened" for n in inbox["notifications"])
    client.post("/v1/monitoring/notifications/%s/read" % inbox["notifications"][0]["id"])
    assert client.get("/v1/monitoring/notifications", params=dict(unread=True)).json()["unread"] == inbox["unread"] - 1
    # the same window is processed once; a later window updates instead of duplicating
    assert mon.run_site("mon-eval", site, as_of)["skipped"] is True
    later = mon.run_site("mon-eval", site, as_of + timedelta(seconds=301))
    assert later["opened"] == 0 and later["updated"] >= 2
    assert len(client.get("/v1/monitoring/alerts", params=dict(site_id=site, limit=200)).json()["alerts"]) == len(alerts)
    for name in ("monitoring.py", "intelligence.py"):
        source = (Path(__file__).resolve().parents[1] / "core" / name).read_text(encoding="utf-8")
        assert "ai_client" not in source and "gemini" not in source.lower()


def test_acknowledge_assign_resolve_with_audit_and_roles(token_for):
    client, site, device, as_of = scenario(token_for, "mon-act")
    mon.run_site("mon-act", site, as_of)
    alert = client.get("/v1/monitoring/alerts", params=dict(site_id=site)).json()["alerts"][0]
    viewer, staff_user = staff(token_for, "mon-act", "viewer"), staff(token_for, "mon-act", "staff")
    assert viewer.post("/v1/monitoring/alerts/%s/acknowledge" % alert["id"], json={}).status_code == 403
    ack = staff_user.post("/v1/monitoring/alerts/%s/acknowledge" % alert["id"], json=dict(note="Looking"))
    assert ack.status_code == 200 and ack.json()["status"] == "acknowledged"
    assert staff_user.post("/v1/monitoring/alerts/%s/acknowledge" % alert["id"], json={}).status_code == 409
    assert staff_user.post("/v1/monitoring/alerts/%s/assign" % alert["id"], json=dict(assignee="plumber")).status_code == 403
    assert client.post("/v1/monitoring/alerts/%s/assign" % alert["id"], json=dict(assignee="plumber")).json()["assigned_to"] == "plumber"
    done = client.post("/v1/monitoring/alerts/%s/resolve" % alert["id"], json=dict(note="Valve replaced")).json()
    assert done["status"] == "resolved" and done["resolution_note"] == "Valve replaced"
    detail = client.get("/v1/monitoring/alerts/%s" % alert["id"]).json()
    assert [e["action"] for e in detail["history"]][::-1][:1] == ["opened"] and {"acknowledged", "assigned", "resolved"} <= {e["action"] for e in detail["history"]}
    assert staff(token_for, "mon-other").get("/v1/monitoring/alerts/%s" % alert["id"]).status_code == 404
    assert staff(token_for, "mon-other").get("/v1/monitoring/alerts").json()["alerts"] == []


def test_schedule_is_idempotent_and_recovers_an_abandoned_run(token_for):
    client = staff(token_for, "mon-sched")
    site = bare_site(client)
    now = datetime.now(UTC)
    window = str(int(now.timestamp() // 300))
    with Session(engine) as db:
        from core.facility import Site
        mon.ensure_schedule(db, db.get(Site, site))
        db.add(mon.MonRun(site_id=site, window=window, tenant="mon-sched", status="running", worker="crashed", lease_until=now - timedelta(minutes=1), started_at=now - timedelta(minutes=6)))
        db.commit()
    recovered = mon.run_site("mon-sched", site, now, "w2")           # a crashed worker's expired lease is retaken
    assert recovered["status"] == "done" and not recovered["skipped"]
    assert mon.run_site("mon-sched", site, now, "w3")["skipped"] is True
    with Session(engine) as db:
        db.add(mon.MonRun(site_id=site, window="busy", tenant="mon-sched", status="running", worker="live", lease_until=now + timedelta(minutes=3), started_at=now))
        db.commit()
    assert client.post("/v1/monitoring/sites/%s" % site, json=dict(interval_s=30)).status_code == 422
    assert client.post("/v1/monitoring/sites/%s" % site, json=dict(interval_s=120)).json()["interval_s"] == 120
    runs = [client.post("/v1/monitoring/sites/%s/run" % site) for _ in range(2)]      # "Evaluate now" is never skipped
    assert [r.status_code for r in runs] == [200, 200], runs[0].text
    assert [r.json()["status"] for r in runs] == ["done", "done"]
    assert len({r.json()["window"] for r in runs}) == 2 and max(len(r.json()["window"]) for r in runs) <= mon.MonRun.window.type.length


def test_worker_cycle_heartbeat_health_and_restart(token_for):
    client, site, device, as_of = scenario(token_for, "mon-cycle")
    health = client.get("/v1/monitoring/health").json()
    assert health["worker_alive"] is False and health["status"] == "degraded"
    now = datetime.now(UTC)
    summary = mon.cycle("worker-test", now=now)
    with Session(engine) as db:
        failures = [(x.site_id, x.last_error) for x in db.scalars(select(mon.MonSchedule).where(mon.MonSchedule.last_status == "failed", mon.MonSchedule.tenant == "mon-cycle"))]
    assert summary["sites"] >= 1 and not failures, failures      # sites of other tests (e.g. rows without a configuration) may fail independently
    assert mon.cycle("worker-test", now=now)["sites"] == 0           # nothing is due until the interval passes
    with Session(engine) as db:                                        # a restarted worker that lost its schedule state repeats the same window
        db.execute(mon.update(mon.MonSchedule).values(next_run_at=now - timedelta(seconds=1)))
        db.commit()
    repeat = mon.cycle("worker-test-2", now=now)
    assert repeat["sites"] >= 1 and repeat["skipped"] >= 1
    with Session(engine) as db:
        assert db.scalar(select(mon.func.count()).select_from(mon.MonRun).where(mon.MonRun.site_id == site, mon.MonRun.status == "done")) == 1
    from core.auth import Member
    health = mon.monitoring_health(Member("mon-cycle", "u", "admin"))
    assert {w["id"] for w in health["workers"]} >= {"worker-test", "worker-test-2"} and health["worker_alive"] is True
    assert client.get("/v1/monitoring/alerts", params=dict(site_id=site)).json()["alerts"]


def test_channel_validation_masking_and_tenant_scope(token_for, monkeypatch):
    monkeypatch.setattr("core.netguard.resolve", lambda host, port: ["93.184.216.34"])
    monkeypatch.setenv("REGEN_EMAIL_ALLOWED_DOMAINS", "example.org")
    client = staff(token_for, "mon-chan")
    assert client.post("/v1/monitoring/channels", json=dict(kind="webhook", target="http://hooks.example.org/x", label="plain")).status_code == 422
    assert client.post("/v1/monitoring/channels", json=dict(kind="webhook", target="https://127.0.0.1/x", label="loop")).status_code == 422
    assert client.post("/v1/monitoring/channels", json=dict(kind="webhook", target="https://u:p@hooks.example.org/x", label="creds")).status_code == 422
    monkeypatch.setattr("core.netguard.resolve", lambda host, port: ["10.0.0.7"])
    assert client.post("/v1/monitoring/channels", json=dict(kind="webhook", target="https://hooks.example.org/x", label="private")).status_code == 422
    monkeypatch.setattr("core.netguard.resolve", lambda host, port: ["93.184.216.34"])
    ok = client.post("/v1/monitoring/channels", json=dict(kind="webhook", target="https://hooks.example.org/secret-path", label="ops"))
    assert ok.status_code == 201
    assert client.post("/v1/monitoring/channels", json=dict(kind="email", target="a@evil.test", label="x")).status_code == 422
    assert client.post("/v1/monitoring/channels", json=dict(kind="email", target="a@example.org\r\nBcc: z@evil.test", label="x")).status_code == 422
    assert client.post("/v1/monitoring/channels", json=dict(kind="email", target="ops@example.org", label="mail")).status_code == 201
    listed = client.get("/v1/monitoring/channels").json()["channels"]
    assert {c["target"] for c in listed} == {"hooks.example.org/…", "o***@example.org"}
    assert staff(token_for, "mon-chan", "staff").post("/v1/monitoring/channels", json=dict(kind="email", target="ops@example.org", label="s")).status_code == 403
    assert staff(token_for, "mon-chan2").get("/v1/monitoring/channels").json()["channels"] == []


def test_delivery_retries_with_backoff_then_succeeds_or_goes_dead(token_for, monkeypatch):
    monkeypatch.setattr("core.netguard.resolve", lambda host, port: ["93.184.216.34"])
    client = staff(token_for, "mon-deliver")
    site = bare_site(client)
    client.post("/v1/monitoring/channels", json=dict(kind="webhook", target="https://hooks.example.org/a", label="ops", min_severity="warning"))
    calls = []

    def flaky(channel, note):
        calls.append(note.id)
        if len(calls) < 3:
            raise OSError("receiver unavailable")
    monkeypatch.setitem(mon.TRANSPORTS, "webhook", flaky)
    t0 = datetime.now(UTC)
    reconcile("mon-deliver", site, t0, hit(severity="critical"))
    assert mon.deliver_due(t0) == dict(delivered=0, retry=1, dead=0)
    assert mon.deliver_due(t0 + timedelta(seconds=10)) == dict(delivered=0, retry=0, dead=0)      # backing off
    assert mon.deliver_due(t0 + timedelta(seconds=31))["retry"] == 1
    assert mon.deliver_due(t0 + timedelta(seconds=100))["delivered"] == 1
    alert = client.get("/v1/monitoring/alerts", params=dict(site_id=site)).json()["alerts"][0]
    deliveries = client.get("/v1/monitoring/alerts/%s" % alert["id"]).json()["deliveries"]
    external = [d for d in deliveries if d["channel_id"] != "inapp"]
    assert external[0]["status"] == "delivered" and external[0]["attempts"] == 3
    assert any(d["channel_id"] == "inapp" and d["status"] == "delivered" for d in deliveries)
    # permanent failure ends dead after the attempt budget; the in-app record is unaffected
    monkeypatch.setitem(mon.TRANSPORTS, "webhook", lambda c, n: (_ for _ in ()).throw(OSError("down")))
    reconcile("mon-deliver", site, t0 + timedelta(minutes=30), hit(key="intel:y", severity="critical"))
    now = t0 + timedelta(minutes=30)
    for _ in range(mon.MAX_ATTEMPTS):
        mon.deliver_due(now)
        now += timedelta(hours=2)
    health = client.get("/v1/monitoring/health").json()
    assert health["external_deliveries"].get("dead") == 2 and health["external_deliveries"].get("delivered") == 1   # new alert plus escalation of the first


def test_webhook_destination_is_rechecked_at_send_time(token_for, monkeypatch):
    monkeypatch.setattr("core.netguard.resolve", lambda host, port: ["93.184.216.34"])
    client = staff(token_for, "mon-ssrf")
    site = bare_site(client)
    client.post("/v1/monitoring/channels", json=dict(kind="webhook", target="https://hooks.example.org/a", label="ops"))
    monkeypatch.setattr("core.netguard.resolve", lambda host, port: ["169.254.169.254"])        # DNS later points at metadata service
    now = datetime.now(UTC)
    reconcile("mon-ssrf", site, now, hit(severity="critical"))
    assert mon.deliver_due(now)["dead"] == 1
    with Session(engine) as db:
        note = db.scalar(select(mon.MonNotification).where(mon.MonNotification.tenant == "mon-ssrf", mon.MonNotification.channel_id != "inapp"))
        assert "non-public" in note.last_error


def test_webhook_payload_is_signed_when_a_key_is_configured(monkeypatch):
    import hashlib, hmac, json
    monkeypatch.setenv("REGEN_WEBHOOK_SIGNING_KEY", "fixture-master-key")
    monkeypatch.setattr("core.netguard.resolve", lambda host, port: ["93.184.216.34"])
    seen = {}

    class Client:
        def __init__(self, **kw): pass
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def post(self, url, content, headers, extensions=None):
            seen.update(url=url, content=content, headers=headers, extensions=extensions)
            return type("R", (), {"status_code": 204})()
    monkeypatch.setattr("httpx.Client", Client)
    channel = mon.MonChannel(id="chan1", target="https://hooks.example.org/a", kind="webhook")
    note = mon.MonNotification(id="n1", payload=dict(title="t"))
    mon.send_webhook(channel, note)
    key = hmac.new(b"fixture-master-key", b"chan1", hashlib.sha256).hexdigest().encode()
    assert seen["headers"]["X-Regen-Signature"] == "sha256=" + hmac.new(key, seen["content"], hashlib.sha256).hexdigest()
    assert json.loads(seen["content"])["id"] == "n1"
    assert seen["url"] == "https://93.184.216.34:443/a" and seen["headers"]["Host"] == "hooks.example.org"
    assert seen["extensions"] == {"sni_hostname": "hooks.example.org"}


def test_acknowledging_stops_escalation_without_closing_the_alert(token_for):
    client = staff(token_for, "mon-ack-esc")
    site = bare_site(client)
    t0 = datetime.now(UTC)
    reconcile("mon-ack-esc", site, t0, hit(severity="critical"), escalate_critical_s=900)
    alert = alert_of("mon-ack-esc", site)
    assert client.post("/v1/monitoring/alerts/%s/acknowledge" % alert.id, json={}).status_code == 200
    assert reconcile("mon-ack-esc", site, t0 + timedelta(hours=3), hit(severity="critical"))["escalated"] == 0
    alert = alert_of("mon-ack-esc", site)
    assert alert.status == "acknowledged" and alert.escalation_level == 0
