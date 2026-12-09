"""Least-privilege site scoping, object-level access and fail-closed behaviour of the operational APIs."""
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from main import app
from tests.facility_fixtures import make_device, make_site, metric, staff
from tests.test_monitoring import hit, reconcile

UTC = timezone.utc


def scoped(token_for, tenant, sites, role="staff"):
    return TestClient(app, headers={"Authorization": token_for(tenant, role, "scoped-user", sites)})


def test_site_scoped_member_sees_only_assigned_sites(token_for):
    admin = staff(token_for, "scope-a")
    one = make_site(admin, name="Scope site one", facility_type="custom", timezone="UTC")
    two = make_site(admin, name="Scope site two", facility_type="custom", timezone="UTC")
    d1, _ = make_device(admin, one, [metric("w", "water_volume", "counter")], name="d1")
    d2, _ = make_device(admin, two, [metric("w", "water_volume", "counter")], name="d2")
    now = datetime.now(UTC)
    reconcile("scope-a", one, now, hit(key="intel:one"))
    reconcile("scope-a", two, now, hit(key="intel:two"))
    wo_one = admin.post("/v1/work-orders", json=dict(site_id=one, title="One")).json()["id"]
    wo_two = admin.post("/v1/work-orders", json=dict(site_id=two, title="Two")).json()["id"]
    member = scoped(token_for, "scope-a", [one])
    assert [s["id"] for s in member.get("/v1/sites").json()] == [one]
    assert member.get("/v1/sites/%s" % two).status_code == 404
    assert [d["id"] for d in member.get("/v1/devices").json()] == [d1]
    assert member.get("/v1/devices/%s/health" % d2).status_code == 404
    assert {a["site_id"] for a in member.get("/v1/monitoring/alerts").json()["alerts"]} == {one}
    alert_two = admin.get("/v1/monitoring/alerts", params=dict(site_id=two)).json()["alerts"][0]["id"]
    assert member.get("/v1/monitoring/alerts/" + alert_two).status_code == 404
    assert member.post("/v1/monitoring/alerts/%s/acknowledge" % alert_two, json={}).status_code == 404
    assert {n["alert_id"] for n in member.get("/v1/monitoring/notifications").json()["notifications"]} <= {
        a["id"] for a in admin.get("/v1/monitoring/alerts", params=dict(site_id=one)).json()["alerts"]}
    assert [o["id"] for o in member.get("/v1/work-orders").json()["work_orders"]] == [wo_one]
    assert member.get("/v1/work-orders/" + wo_two).status_code == 404
    assert member.post("/v1/work-orders", json=dict(site_id=two, title="x")).status_code == 404
    assert member.get("/v1/sites/%s/intelligence" % two).status_code == 404
    assert member.get("/v1/sites/%s/analysis" % two).status_code == 404
    assert member.get("/v1/sites/%s/outcomes" % two).status_code == 404
    assert member.get("/v1/sites/%s/zones" % two).status_code == 404


def test_scoped_administrators_cannot_use_tenant_wide_powers(token_for):
    admin = staff(token_for, "scope-b")
    site = make_site(admin, name="Scoped admin site", facility_type="custom", timezone="UTC")
    limited = scoped(token_for, "scope-b", [site], role="admin")
    assert limited.post("/v1/sites", json=dict(name="New", config=dict(facility_type="custom", timezone="UTC", currency="INR", pin="600001"))).status_code == 403
    assert limited.post("/v1/monitoring/channels", json=dict(kind="webhook", target="https://hooks.example.org/x", label="x")).status_code == 403
    assert limited.get("/v1/monitoring/channels").status_code == 403
    assert limited.get("/v1/sites/%s" % site).status_code == 200


def test_malformed_scope_claims_fail_closed(token_for):
    for sites in ("site-id", [1], ["x" * 40], ["ok"] * 201):
        client = TestClient(app, headers={"Authorization": token_for("scope-c", "admin", "u", sites)})
        assert client.get("/v1/sites").status_code == 401, sites
    assert TestClient(app, headers={"Authorization": token_for("scope-c", "admin", "u", [])}).get("/v1/sites").status_code == 403


def test_unauthenticated_and_cross_tenant_access_is_refused_everywhere(token_for):
    anonymous = TestClient(app)
    for path in ("/v1/sites", "/v1/devices", "/v1/monitoring/alerts", "/v1/monitoring/notifications", "/v1/work-orders", "/v1/waste-recoveries",
                 "/v1/control-policy", "/v1/monitoring/health", "/v1/monitoring/channels"):
        assert anonymous.get(path).status_code == 401, path
    for method, path in (("post", "/v1/work-orders"), ("post", "/v1/outcomes"), ("post", "/v1/monitoring/channels")):
        assert getattr(anonymous, method)(path, json={}).status_code == 401, path
    assert anonymous.get("/v1/interface").status_code == 200                      # the public contract document only


def test_redaction_headers_metrics_and_config_validation(token_for, monkeypatch):
    from core import observability
    from core.config_check import problems
    secret = "Authorization: Bearer abcdefghijklmnop1234 and rgd_deadbeef01234567.sECRETsecret0123 postgresql://user:pw@db/x password=hunter22222"
    cleaned = observability.redact(secret)
    assert "abcdefghijklmnop1234" not in cleaned and "sECRETsecret0123" not in cleaned and "user:pw" not in cleaned and "hunter22222" not in cleaned
    response = staff(token_for, "scope-obs").get("/v1/sites", headers={"X-Request-ID": "trace-12345678"})
    assert response.headers["X-Request-ID"] == "trace-12345678" and response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["Cache-Control"] == "no-store"
    assert TestClient(app).get("/v1/interface", headers={"X-Request-ID": "bad id\r\n"}).headers["X-Request-ID"] != "bad id"
    monkeypatch.delenv("REGEN_METRICS_TOKEN", raising=False)
    assert TestClient(app).get("/metrics").status_code == 404
    monkeypatch.setenv("REGEN_METRICS_TOKEN", "m" * 32)
    assert TestClient(app).get("/metrics", headers={"Authorization": "Bearer wrong"}).status_code == 404
    page = TestClient(app).get("/metrics", headers={"Authorization": "Bearer " + "m" * 32})
    assert page.status_code == 200 and "regen_http_requests_total" in page.text and "regen_monitor_worker_heartbeat_age_seconds" in page.text
    errors, warnings = problems({})
    assert any("PostgreSQL" in e for e in errors) and any("production" in e for e in errors) and warnings
    good = dict(REGEN_ENV="production", DATABASE_URL="postgresql+psycopg://u@h/db", REGEN_AUTH_ISSUER="https://id.example.org", REGEN_AUTH_AUDIENCE="a",
                REGEN_AUTH_CERT_FILE=__file__, ALLOWED_ORIGINS="https://app.example.org", REGEN_WEBHOOK_ALLOWED_HOSTS="hooks.example.org", REGEN_WEBHOOK_SIGNING_KEY="k")
    assert problems(good) == ([], [])
    assert problems(dict(good, ALLOWED_ORIGINS="*"))[0] and problems(dict(good, REGEN_DEV_IDENTITY="1"))[0] and problems(dict(good, REGEN_SMTP_HOST="smtp"))[0]


def test_scaling_and_limit_settings_are_validated_before_start():
    from core.config_check import problems
    good = dict(REGEN_ENV="production", DATABASE_URL="postgresql+psycopg://u@h/db", REGEN_AUTH_ISSUER="https://id.example.org", REGEN_AUTH_AUDIENCE="a",
                REGEN_AUTH_CERT_FILE=__file__, ALLOWED_ORIGINS="https://app.example.org", REGEN_WEBHOOK_ALLOWED_HOSTS="h.example.org", REGEN_WEBHOOK_SIGNING_KEY="k",
                REGEN_API_WORKERS="4", REGEN_DB_POOL_SIZE="10", REGEN_INTEL_CACHE_TTL_S="30", REGEN_RATE_LIMIT="300/minute",
                REGEN_TRUSTED_PROXIES="172.30.77.10/32,127.0.0.1")
    assert problems(good) == ([], [])
    for name, bad in [("REGEN_API_WORKERS", "0"), ("REGEN_DB_POOL_SIZE", "x"), ("REGEN_INTEL_CACHE_TTL_S", "-1"), ("REGEN_RATE_LIMIT", "lots"),
                      ("REGEN_DEVICE_IP_RATE_LIMIT", "5 per"), ("REGEN_TRUSTED_PROXIES", "10.0.0.0/8, not-a-network")]:
        errors, _ = problems(dict(good, **{name: bad}))
        assert errors and any(name in e for e in errors), (name, errors)


def test_a_shortened_traceback_keeps_the_exception_and_stays_redacted():
    import json
    import logging
    import sys
    from core import observability
    try:
        raise OSError("failed to resolve host; password=hunter22222 " + "x" * 6000 + " final-cause")
    except OSError:
        record = logging.LogRecord("regen.test", logging.ERROR, __file__, 1, "cycle failed", None, sys.exc_info())
    trace = json.loads(observability.JsonFormatter().format(record))["exception"]
    assert trace.startswith("Traceback") and trace.endswith("final-cause") and len(trace) <= 4010 and "hunter22222" not in trace
