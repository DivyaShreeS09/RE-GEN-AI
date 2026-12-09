"""Cross-site and cross-tenant access to every kind of record, including those that belong to no site."""
from datetime import datetime, timezone
from io import BytesIO
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from core.database import engine, save_run
from core.recovery import Mission
from main import app
from tests.facility_fixtures import make_site
from tests.test_access_sweep import auth_names, full_path, walk

UTC = timezone.utc


@pytest.fixture
def world(token_for):
    """Organization A with two sites, organization B with one, and members with different grants."""
    a, b = "authz-a-" + uuid4().hex[:8], "authz-b-" + uuid4().hex[:8]

    def client(tenant, role, subject, sites):
        return TestClient(app, headers={"Authorization": token_for(tenant, role, subject, sites)})

    owner, other_owner = client(a, "admin", "owner-a", "*"), client(b, "admin", "owner-b", "*")
    one, two = make_site(owner, name="A one"), make_site(owner, name="A two")
    make_site(other_owner, name="B one")
    users = dict(owner=owner, outsider=other_owner,
                 admin1=client(a, "admin", "admin-1", [one]), staff1=client(a, "staff", "staff-1", [one]),
                 viewer1=client(a, "viewer", "viewer-1", [one]), staff2=client(a, "staff", "staff-2", [two]),
                 admin2=client(a, "admin", "admin-2", [two]))
    return dict(users, tenant=a, one=one, two=two, client=client, ids=dict(a=a, b=b))


def batch(**over):
    return {**dict(request_id=str(uuid4()), material="cardboard", quantity_g=5000, service_pin="600001",
                   condition="good", contaminated=False), **over}


def upload(client, name="Authz org"):
    response = client.post("/analyze/upload", data=dict(org_name=name, manual_water_liters="900"))
    assert response.status_code == 200, response.text
    return response.json()["analysis_id"]


def statuses(client, calls):
    return {path: client.request(method, path, **({"json": body} if body is not None else {})).status_code
            for method, path, body in calls}


@pytest.mark.parametrize("grant", [None, [], "all", "ALL", 5])
def test_organization_wide_access_needs_the_explicit_claim(token_for, signing_key, grant):
    """No claim, an empty list or anything but "*" grants no access: absence is never organization-wide."""
    import time
    from google.auth import crypt, jwt
    metadata = {"tenant_id": "authz-claim", "regen_role": "admin"}
    if grant is not None:
        metadata["regen_sites"] = grant
    now = int(time.time())
    token = jwt.encode(crypt.RSASigner(signing_key), dict(iss="fixture-issuer", aud="fixture-audience", sub="u", exp=now + 600,
                                                          iat=now, app_metadata=metadata)).decode()
    client = TestClient(app, headers={"Authorization": "Bearer " + token})
    for path in ("/v1/sites", "/v1/work-orders", "/missions", "/history/x", "/devices", "/recovery/opportunities"):
        assert client.get(path).status_code in (401, 403), (grant, path)
    assert client.post("/missions", json=batch()).status_code in (401, 403)


def test_upload_analyses_are_private_to_their_creator_and_organization_wide_members(world):
    run = upload(world["staff1"])
    record = "/report/%d/audit-record" % run
    for name in ("staff1", "owner"):
        assert world[name].get(record).status_code == 200, name
        assert world[name].get(record + ".pdf").status_code == 200, name
        assert [r["id"] for r in world[name].get("/history/Authz org").json()["runs"]] == [run]
    for name in ("staff2", "admin2", "admin1", "viewer1", "outsider"):       # same site or not: it is not their record
        assert world[name].get(record).status_code == 404, name
        assert world[name].get(record + ".pdf").status_code == 404, name
        assert world[name].get("/history/Authz org").json()["runs"] == [], name
        goal = dict(analysis_id=run, goal="water", request_id=str(uuid4()))
        assert world[name].post("/analysis-missions", json=goal).status_code in (403, 404), name
    assert world["admin2"].delete("/history/runs/%d" % run).status_code == 404
    assert world["outsider"].delete("/history/runs/%d" % run).status_code == 404
    assert world["owner"].get(record).status_code == 200
    assert world["owner"].delete("/history/runs/%d" % run).status_code == 200


def test_a_legacy_run_without_a_recorded_creator_is_organization_wide_only(world):
    run = save_run("Legacy org", "University", 1, None, 0, 0, 0, 0, 0, {}, tenant=world["tenant"])
    assert world["owner"].get("/report/%d/audit-record" % run).status_code == 200
    for name in ("admin1", "staff1", "staff2"):
        assert world[name].get("/report/%d/audit-record" % run).status_code == 404, name
        assert world[name].get("/history/Legacy org").json()["runs"] == []


def mission_calls(mission):
    base = "/missions/" + mission
    return [("GET", base, None), ("GET", base + "/passport.pdf", None),
            ("POST", base + "/transitions", dict(version=1, action="cancel")),
            ("POST", base + "/refresh", dict(version=1)),
            ("POST", base + "/clarifications", dict(version=1, answer="x", evidence_ref="x", disposition="unresolved")),
            ("POST", base + "/processing-evidence", dict(receipt_ref="x", processed_g=1)),
            ("POST", "/recovery/relay", dict(mission_id=mission, purpose="confirm_quote"))]


def test_a_site_recovery_mission_follows_site_membership(world):
    body = batch(site_id=world["one"])
    created = world["staff1"].post("/missions", json=body)
    assert created.status_code == 200, created.text
    mission = created.json()["id"]
    for name in ("owner", "admin1", "staff1", "viewer1"):
        assert world[name].get("/missions/" + mission).status_code == 200, name
        assert mission in [m["id"] for m in world[name].get("/missions").json()], name
    for name in ("staff2", "admin2", "outsider"):
        got = statuses(world[name], mission_calls(mission))
        assert set(got.values()) <= {403, 404}, (name, got)
        assert mission not in [m["id"] for m in world[name].get("/missions").json()]
    replay = world["staff2"].post("/missions", json=body)           # the same request identifier and inputs
    assert replay.status_code in (404, 409) and mission not in replay.text
    assert world["staff2"].post("/missions", json=batch(site_id=world["one"])).status_code == 404
    assert world["outsider"].post("/missions", json=batch(site_id=world["one"])).status_code == 404
    assert world["owner"].get("/missions/" + mission).json()["version"] == 1       # nothing sent from outside was applied


def test_a_facility_recovery_mission_is_not_listed_as_an_investigation(world):
    path = "/v1/sites/%s/investigations" % world["one"]
    opened = world["staff1"].post(path, json=dict(request_id=str(uuid4()), goal="resource_review"))
    assert opened.status_code < 300, opened.text
    assert world["staff1"].post("/missions", json=batch(site_id=world["one"])).status_code == 200
    assert [m["id"] for m in world["owner"].get(path).json()["investigations"]] == [opened.json()["id"]]


def test_a_mission_without_a_site_is_its_creators_and_organization_wide(world):
    mission = world["staff1"].post("/missions", json=batch()).json()["id"]
    assert world["staff1"].get("/missions/" + mission).status_code == 200
    assert world["owner"].get("/missions/" + mission).status_code == 200
    for name in ("admin1", "viewer1", "staff2", "outsider"):
        assert world[name].get("/missions/" + mission).status_code == 404, name
        assert mission not in [m["id"] for m in world[name].get("/missions").json()], name
    with Session(engine) as db:                                     # as stored before creators were recorded
        row = db.get(Mission, mission)
        row.result = {k: v for k, v in row.result.items() if k != "owner"}
        db.commit()
    assert world["staff1"].get("/missions/" + mission).status_code == 404
    assert world["owner"].get("/missions/" + mission).status_code == 200


def test_relay_queue_and_collectives_do_not_cross_sites(world):
    day = datetime.now(UTC).date().replace(year=datetime.now(UTC).year + 1).isoformat()
    shared = dict(collective_consent=True, collection_date=day)
    first = world["staff1"].post("/missions", json=batch(site_id=world["one"], **shared)).json()["id"]
    second = world["staff2"].post("/missions", json=batch(site_id=world["two"], **shared)).json()["id"]
    assert world["admin2"].post("/recovery/relay", json=dict(mission_id=second, purpose="confirm_quote")).status_code == 200
    assert world["admin1"].get("/recovery/relay").json() == []
    assert [r["mission_id"] for r in world["admin2"].get("/recovery/relay").json()] == [second]
    for name in ("admin1", "admin2"):
        assert world[name].post("/recovery/collectives", json=dict(mission_ids=[first, second])).status_code == 403, name
    assert world["outsider"].post("/recovery/collectives", json=dict(mission_ids=[first, second])).status_code == 404
    with Session(engine) as db:                                     # a pairing recorded for administrator review
        row = db.get(Mission, second)
        row.events = [*row.events, dict(at=row.events[0]["at"], agent="Waste-to-Wealth Agent", action="find_collective",
                                        candidates=[dict(mission_id=first, combined_g=10000)])]
        db.commit()
    assert first not in world["staff2"].get("/missions/" + second).text
    assert first in world["owner"].get("/missions/" + second).text


def test_analysis_missions_and_their_jobs_follow_the_creator(world):
    run = upload(world["staff1"])
    created = world["staff1"].post("/analysis-missions", json=dict(analysis_id=run, goal="water", request_id=str(uuid4())))
    assert created.status_code == 200, created.text
    mission = created.json()["id"]
    job = world["staff1"].post("/analysis-missions/%s/queue" % mission).json()["id"]
    calls = [("POST", "/analysis-missions/%s/execute" % mission, dict(version=1)),
             ("POST", "/analysis-missions/%s/steps" % mission, dict(version=1, action="advance")),
             ("POST", "/analysis-missions/%s/queue" % mission, None),
             ("GET", "/execution-jobs/" + job, None), ("POST", "/execution-jobs/%s/run" % job, None)]
    for name in ("staff2", "admin1", "outsider"):
        got = statuses(world[name], calls)
        assert set(got.values()) <= {404, 409}, (name, got)
    assert world["staff1"].get("/execution-jobs/" + job).json()["status"] == "queued"
    assert world["owner"].get("/missions/" + mission).json()["version"] == 1


def test_material_photos_are_not_readable_through_a_guessed_or_shared_identifier(world):
    from PIL import Image
    image = BytesIO()
    Image.new("RGB", (8, 8)).save(image, "PNG")
    photo = world["staff1"].post("/recovery/photos", files=dict(file=("m.png", image.getvalue(), "image/png"))).json()["id"]
    assert world["staff2"].get("/recovery/photos/" + photo).status_code == 404       # not yet attached to anything
    assert world["staff1"].post("/missions", json=batch(site_id=world["one"], photo_id=photo)).status_code == 200
    for name in ("owner", "staff1", "viewer1"):
        assert world[name].get("/recovery/photos/" + photo).status_code == 200, name
    for name in ("staff2", "admin2", "outsider"):
        assert world[name].get("/recovery/photos/" + photo).status_code == 404, name
    assert world["staff2"].post("/missions", json=batch(site_id=world["two"], photo_id=photo)).status_code == 404


def test_organization_records_need_organization_wide_access(world):
    meter = dict(zone_id="z", metric="water_counter", calibration_ref="c", calibration_due="2099-01-01T00:00:00Z", interval_seconds=60)
    device = world["owner"].post("/devices", json=meter)
    assert device.status_code == 201, device.text
    base = "/devices/" + device.json()["id"]
    now = datetime.now(UTC).isoformat()
    calls = [("GET", "/devices", None), ("POST", "/devices", meter), ("GET", base + "/observations", None), ("GET", base + "/balance", None),
             ("POST", base + "/manual", dict(timestamp=now, value=1, unit="L")), ("POST", base + "/work-orders", None),
             ("POST", "/work-orders/x/verify", dict(maintenance_ref="x", completed_at=now)),
             ("GET", "/recovery/services", None),
             ("POST", "/recovery/services/x/review", dict(decision="revoked", confirmation_ref="x")),
             ("POST", "/recovery/guidance", dict(material="foam", source_document="d", review_question="q", expires="2099-01-01T00:00:00Z")),
             ("POST", "/v1/facility-templates", dict(key="intruder", name="x", facility_type="custom")),
             ("GET", "/v1/monitoring/channels", None), ("POST", "/v1/maintenance/run", None),
             ("POST", "/v1/sites", dict(name="x", config=dict(facility_type="custom", timezone="UTC", currency="INR", pin="600001")))]
    got = statuses(world["admin1"], calls)
    assert set(got.values()) == {403}, got
    assert world["admin1"].post(base + "/import", files=dict(file=("a.csv", b"timestamp,value,unit\n", "text/csv"))).status_code == 403
    assert world["admin1"].post("/analysis-missions", json=dict(analysis_id=upload(world["admin1"]), device_id=device.json()["id"],
                                                                 goal="water", request_id=str(uuid4()))).status_code == 403
    assert world["outsider"].get(base + "/observations").status_code == 404


# Every authenticated route has one stated policy; adding a route without deciding on one fails here.
POLICY = {
    "site": "Records of one facility: site membership (swept for every object route in test_access_sweep).",
    "creator": "Records without a site, or missions: their creator or site, else organization-wide access (tested above).",
    "organization": "Organization-wide access required (tested above).",
    "reference": "Shared organization reference data or the caller's own submission; no site records.",
    "stateless": "Computes from the request alone; stores nothing readable by others.",
}
LEGACY_ROUTES = {
    "creator": ["/analysis-missions", "/analysis-missions/{identifier}/execute", "/analysis-missions/{identifier}/queue",
                "/analysis-missions/{identifier}/steps", "/execution-jobs/{identifier}", "/execution-jobs/{identifier}/run",
                "/history/runs/{analysis_id}", "/history/{org_name}", "/missions", "/missions/{identifier}",
                "/missions/{identifier}/clarifications", "/missions/{identifier}/passport.pdf",
                "/missions/{identifier}/processing-evidence", "/missions/{identifier}/refresh", "/missions/{identifier}/transitions",
                "/recovery/photos/{identifier}", "/recovery/relay", "/report/{analysis_id}/audit-record",
                "/report/{analysis_id}/audit-record.pdf"],
    "organization": ["/devices", "/devices/{identifier}/balance", "/devices/{identifier}/import", "/devices/{identifier}/manual",
                     "/devices/{identifier}/observations", "/devices/{identifier}/work-orders", "/work-orders/{identifier}/verify",
                     "/recovery/collectives", "/recovery/guidance", "/recovery/services/{identifier}/review"],
    "reference": ["/postal/{pin}", "/recovery/directory/{pin}", "/recovery/opportunities", "/recovery/services",
                  "/recovery/services/{identifier}/publication", "/recovery/services/{identifier}/reports", "/recovery/photos"],
    "stateless": ["/analyze/upload", "/analyze/waste", "/analyze/waste/inventory", "/interpret/datasets", "/upload/validate"],
}
V1_WITHOUT_AN_OBJECT = {"/v1/access-revocations", "/v1/control-policy", "/v1/devices", "/v1/facility-templates", "/v1/maintenance/run", "/v1/monitoring/alerts",
                        "/v1/monitoring/channels", "/v1/monitoring/health", "/v1/monitoring/notifications", "/v1/outcomes",
                        "/v1/sites", "/v1/waste-recoveries", "/v1/work-orders"}


def test_every_authenticated_route_has_a_stated_policy():
    legacy = {path for paths in LEGACY_ROUTES.values() for path in paths}
    assert set(LEGACY_ROUTES) <= set(POLICY)
    found = {full_path(r) for r in walk(app.routes) if set(auth_names(r.dependant)) & {"require_member", "expensive_member"}}
    unclassified = {p for p in found if not (p.startswith("/v1/") and ("{" in p or p in V1_WITHOUT_AN_OBJECT)) and p not in legacy}
    assert not unclassified, "State the authorization policy of: %s" % sorted(unclassified)
    assert legacy <= found, sorted(legacy - found)


def test_lists_without_a_site_filter_return_only_granted_sites(world):
    for site in (world["one"], world["two"]):
        assert world["owner"].post("/v1/work-orders", json=dict(site_id=site, title="Check")).status_code == 201
        assert world["owner"].post("/v1/waste-recoveries", json=dict(site_id=site, stream="dry", material="paper")).status_code == 201
    for name, site in (("staff1", world["one"]), ("staff2", world["two"])):
        client = world[name]
        assert [s["id"] for s in client.get("/v1/sites").json()] == [site]
        assert {o["site_id"] for o in client.get("/v1/work-orders").json()["work_orders"]} == {site}
        assert {r["site_id"] for r in client.get("/v1/waste-recoveries").json()["recoveries"]} == {site}
        other = world["two"] if site == world["one"] else world["one"]
        for path in ("/v1/work-orders", "/v1/waste-recoveries", "/v1/devices", "/v1/monitoring/alerts"):
            body = client.get(path, params=dict(site_id=other)).json()
            assert other not in str(body), (name, path)


def test_a_cached_result_is_never_served_without_authorization(world, monkeypatch):
    monkeypatch.setenv("REGEN_INTEL_CACHE_TTL_S", "30")
    config = dict(facility_type="custom", timezone="UTC", currency="INR", pin="600001")
    site = world["owner"].post("/v1/sites", json=dict(name="Cached", config=dict(config, modules=["water", "energy", "benchmarking"]))).json()["id"]
    paths = ["/v1/sites/%s/%s" % (site, name) for name in ("intelligence", "benchmark", "score", "loss-map", "action-plan", "report")]
    for path in paths:
        assert world["owner"].get(path).status_code == 200, path          # now cached for this site
    for name in ("staff1", "staff2", "admin1", "outsider"):
        for path in paths:
            assert world[name].get(path).status_code == 404, (name, path)
