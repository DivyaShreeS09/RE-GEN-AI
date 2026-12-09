"""Adversarial access tests: every object route against outsiders, public-route rate limiting and zone layout writes."""
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
from sqlalchemy import delete
from sqlalchemy.orm import Session

from core import ratelimit
from core.database import engine
from core.monitoring import MonChannel, MonNotification
from main import PUBLIC_ROUTES, app
from tests.facility_fixtures import make_device, make_site, metric, staff
from tests.test_monitoring import hit, reconcile

UTC = timezone.utc


def walk(routes):
    for route in routes:
        if isinstance(route, APIRoute):
            yield route
        elif hasattr(route, "original_router"):
            yield from walk(route.original_router.routes)


def auth_names(dependant):
    for child in dependant.dependencies:
        yield getattr(child.call, "__name__", "")
        yield from auth_names(child)


def full_path(route):
    return route.path if route.path.startswith("/") else "/" + route.path


def request(client, method, path, body, params):
    return client.request(method, path, params=params, **({"json": body} if body is not None else {}))


@pytest.fixture
def estate(token_for, monkeypatch):
    """One tenant with two facilities; every kind of addressable object belongs to the first one."""
    monkeypatch.setattr("core.netguard.resolve", lambda host, port: ["93.184.216.34"])
    tenant = "sweep-" + uuid4().hex[:8]
    owner = staff(token_for, tenant)
    site = make_site(owner, name="Swept site", facility_type="custom", timezone="UTC")
    other = make_site(owner, name="Neighbour site", facility_type="custom", timezone="UTC")
    zone = owner.post("/v1/sites/%s/zones" % site, json=dict(name="Plant", kind="room")).json()["id"]
    asset = owner.post("/v1/sites/%s/assets" % site, json=dict(name="Pump", asset_type="pump", zone_id=zone)).json()["id"]
    device, _ = make_device(owner, site, [metric("w", "water_volume", "counter")], zone_id=zone, asset_id=asset)
    reconcile(tenant, site, datetime.now(UTC), hit(key="intel:sweep"))
    alert = owner.get("/v1/monitoring/alerts", params=dict(site_id=site)).json()["alerts"][0]["id"]
    order = owner.post("/v1/work-orders", json=dict(site_id=site, title="Check pump")).json()["id"]
    notes = owner.get("/v1/monitoring/notifications").json()["notifications"]
    channel = owner.post("/v1/monitoring/channels", json=dict(kind="webhook", target="https://hooks.example.org/x", label="ops"))
    assert channel.status_code == 201, channel.text
    recovery = owner.post("/v1/waste-recoveries", json=dict(site_id=site, stream="dry", material="cardboard", estimated_kg=5))
    assert recovery.status_code == 201, recovery.text
    job = owner.post("/v1/sites/%s/report-jobs" % site, json={})
    assert job.status_code == 202, job.text
    revocation = owner.post("/v1/access-revocations", json=dict(subject="sweep-nobody", reason="sweep"))
    assert revocation.status_code == 201, revocation.text
    ids = dict(revocation_id=revocation.json()["id"], site_id=site, version=1, zone_id=zone, asset_id=asset, device_id=device, alert_id=alert, order_id=order,
               note_id=notes[0]["id"], channel_id=channel.json()["id"], recovery_id=recovery.json()["id"], job_id=job.json()["id"])
    yield dict(tenant=tenant, owner=owner, site=site, other=other, ids=ids)
    with Session(engine) as db:      # delivery and monitoring cycles are global: leave no channel or outbox for later tests
        db.execute(delete(MonNotification).where(MonNotification.tenant == tenant))
        db.execute(delete(MonChannel).where(MonChannel.tenant == tenant))
        db.commit()


def sweep_requests(ids):
    """(method, path, body, params) for every authenticated /v1 route that addresses an object. A new route without an
    entry for its body fails here, so it cannot be added without being swept."""
    now = datetime.now(UTC)
    step = dict(expected_version=1)
    config = dict(facility_type="custom", timezone="UTC", currency="INR", pin="600001")
    bodies = {
        "/v1/sites/{site_id}/config": dict(expected_version=1, comment="x", config=config),
        "/v1/sites/{site_id}/zones": dict(name="Intruder"),
        "/v1/zones/{zone_id}/move": dict(parent_id=None),
        "/v1/zones/{zone_id}/layout": dict(layout=None),
        "/v1/sites/{site_id}/assets": dict(name="x", asset_type="x"),
        "/v1/assets/{asset_id}/maintenance": dict(kind="x", reference="x", performed_at=now.isoformat()),
        "/v1/devices/{device_id}/enrollment": None,
        "/v1/devices/{device_id}/rotate": {},
        "/v1/devices/{device_id}/revoke": dict(reason="x"),
        "/v1/devices/{device_id}/calibrations": dict(performed_at=now.isoformat(), valid_until=(now + timedelta(days=9)).isoformat(), status="pass", reference="x"),
        "/v1/access-revocations/{revocation_id}/lift": None,
        "/v1/sites/{site_id}/report-jobs": {},
        "/v1/sites/{site_id}/investigations": dict(request_id=str(uuid4()), goal="water"),
        "/v1/monitoring/alerts/{alert_id}/acknowledge": {},
        "/v1/monitoring/alerts/{alert_id}/assign": dict(assignee="x"),
        "/v1/monitoring/alerts/{alert_id}/resolve": {},
        "/v1/monitoring/sites/{site_id}": {},
        "/v1/monitoring/sites/{site_id}/run": None,
        "/v1/monitoring/notifications/{note_id}/read": None,
        "/v1/work-orders/{order_id}/investigate": step,
        "/v1/work-orders/{order_id}/assign": dict(step, assignee="x"),
        "/v1/work-orders/{order_id}/request-approval": step,
        "/v1/work-orders/{order_id}/approve": step,
        "/v1/work-orders/{order_id}/start": step,
        "/v1/work-orders/{order_id}/complete": dict(step, notes="done", completed_at=now.isoformat()),
        "/v1/work-orders/{order_id}/verify": step,
        "/v1/work-orders/{order_id}/close": step,
        "/v1/work-orders/{order_id}/cancel": step,
        "/v1/waste-recoveries/{recovery_id}/verify": dict(receipt_ref="x", actual_kg=1, actual_revenue_minor=0, currency="INR"),
    }
    window = dict(start=(now - timedelta(days=1)).isoformat(), end=now.isoformat())
    params = {
        "/v1/devices/{device_id}/observations": dict(metric="w"),
        "/v1/devices/{device_id}/export.csv": dict(metric="w", **window),
        "/v1/devices/{device_id}/aggregates": dict(metric="w", resolution="hour"),
    }
    for route in walk(app.routes):
        path = full_path(route)
        if not path.startswith("/v1/") or "{" not in path or not set(auth_names(route.dependant)) & {"require_member", "expensive_member"}:
            continue
        for method in route.methods:
            if method == "POST":
                assert path in bodies, "Add %s to the access sweep." % path
            yield method, path.format(**ids), bodies.get(path) if method == "POST" else None, params.get(path)


def test_no_object_route_is_reachable_from_outside_its_tenant_or_site(token_for, estate):
    outsider = staff(token_for, "sweep-outsider-" + uuid4().hex[:8])
    neighbour = TestClient(app, headers={"Authorization": token_for(estate["tenant"], "admin", "scoped", [estate["other"]])})
    viewer = staff(token_for, estate["tenant"], role="viewer")
    anonymous = TestClient(app)
    swept = list(sweep_requests(estate["ids"]))
    assert len(swept) >= 50
    for method, path, body, params in swept:
        if method == "GET":                                    # positive control: the identifiers are real
            control = request(estate["owner"], method, path, body, params)
            assert control.status_code in (200, 409), (path, control.status_code, control.text)
        assert request(anonymous, method, path, body, params).status_code == 401, path
        for who, client in (("outsider", outsider), ("neighbour", neighbour)):
            status = request(client, method, path, body, params).status_code
            assert status in (403, 404), (who, method, path, status)
        if method != "GET":
            assert request(viewer, method, path, body, params).status_code == 403, ("viewer", method, path)
    after = estate["owner"].get("/v1/sites/%s/hierarchy" % estate["site"]).json()
    assert [z["name"] for z in after["zones"]] == ["Plant"]       # nothing an outsider sent was applied


def test_every_route_without_member_authentication_is_a_known_public_or_device_route():
    device_authenticated = {"/v1/devices/{device_id}/telemetry", "/v1/devices/{device_id}/heartbeat", "/devices/{identifier}/telemetry"}
    operational = {"/health", "/ready", "/metrics"}
    for route in walk(app.routes):
        if set(auth_names(route.dependant)) & {"require_member", "expensive_member"}:
            continue
        path = full_path(route)
        if path in device_authenticated or path in operational:
            continue
        concrete = path.replace("{dataset_type}", "water").replace("{action_id}", "W1").replace("{token}", "abc")
        assert PUBLIC_ROUTES.fullmatch(concrete), "Unauthenticated route without an anonymous limit: " + path


@pytest.mark.parametrize("method,path", [("GET", "/analyze/water"), ("GET", "/dashboard/summary"), ("POST", "/actions/W1/execute"),
                                         ("POST", "/devices/unknown/telemetry")])
def test_a_junk_authorization_header_does_not_lift_the_anonymous_limit(monkeypatch, method, path):
    monkeypatch.setattr(ratelimit.limiter, "enabled", True)
    monkeypatch.setenv("REGEN_ANON_REQUESTS_PER_MIN", "3")
    address = "203.0.113.%d" % (uuid4().int % 250 + 1)
    client = TestClient(app, client=(address, 1000), headers={"Authorization": "Bearer junk-" + uuid4().hex})
    body = [dict(timestamp=datetime.now(UTC).isoformat(), value=1, unit="L")] if "telemetry" in path else None
    statuses = [request(client, method, path, body, None).status_code for _ in range(6)]
    assert 429 in statuses, statuses


def test_zone_layout_is_saved_validated_cleared_and_admin_only(token_for, estate):
    owner, zone = estate["owner"], estate["ids"]["zone_id"]
    placement = dict(x=2, y=3.5, width=4, depth=4, height=1)
    saved = owner.post("/v1/zones/%s/layout" % zone, json=dict(layout=placement))
    assert saved.status_code == 200 and saved.json()["layout"] == placement
    tree = owner.get("/v1/sites/%s/hierarchy" % estate["site"]).json()
    assert tree["zones"][0]["layout"] == placement
    for bad in (dict(placement, width=0), dict(placement, height=1e9), dict(placement, extra=1), {"x": 1}):
        assert owner.post("/v1/zones/%s/layout" % zone, json=dict(layout=bad)).status_code == 422, bad
    assert staff(token_for, estate["tenant"], role="staff").post("/v1/zones/%s/layout" % zone, json=dict(layout=None)).status_code == 403
    cleared = owner.post("/v1/zones/%s/layout" % zone, json=dict(layout=None))
    assert cleared.status_code == 200 and cleared.json()["layout"] is None and "layout_x" not in cleared.json()["attributes"]
