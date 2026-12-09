"""Facility loss map, score, projections, benchmark, waste, action plan and investigations over invented measurements."""
import uuid
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from main import app
from tests.facility_fixtures import hour_floor, make_device, make_site, metric, staff
from tests.intel_fixtures import SCHEDULE, TARIFFS, bulk_history, calibrate, counter, feed

pytestmark = pytest.mark.usefixtures("bulk_history")
WATER = metric("water", "water_volume", "counter", expected_interval_s=900)
FACTOR = [dict(resource="water", unit="kL", kg_co2e_per_unit=0.5, valid_from="2020-01-01", source="fixture factor")]
MODULES = ["waste_to_wealth", "water", "benchmarking", "regen_score", "hardware", "reporting"]     # no energy meter here


def zone(client, site, name):
    response = client.post("/v1/sites/%s/zones" % site, json=dict(name=name, kind="building"))
    assert response.status_code == 201, response.text
    return response.json()["id"]


def burst(now):
    """20 L/h, with 500 L/h for three hours a few hours ago, plus a smaller one a week earlier."""
    def rate(t):
        age = (now - t) / timedelta(hours=1)
        return 500 if 3 < age <= 6 else 200 if 171 < age <= 174 else 20
    return rate


def water_site(client, modules=MODULES, days=21, **cfg):
    site = make_site(client, facility_type="hotel", timezone="UTC", schedules=SCHEDULE, tariffs=TARIFFS, modules=modules,
                     operating_context=dict(denominator="room", value=40, source="fixture register"), **cfg)
    metered, empty = zone(client, site, "Block A"), zone(client, site, "Block B")
    device, token = make_device(client, site, [WATER], zone_id=metered)
    calibrate(client, device)
    now = hour_floor()
    feed(device, token, "water", "L", counter(now, days, burst(now)))
    return site, metered, empty, device


def get(client, site, view, **params):
    response = client.get("/v1/sites/%s/%s" % (site, view), params=params)
    assert response.status_code == 200, response.text
    return response.json()


def test_views_use_the_measured_evidence_and_nothing_else(token_for):
    client = staff(token_for, "ins-views")
    site, metered, empty, device = water_site(client, emission_factors=FACTOR)

    view = get(client, site, "loss-map")
    zones = {z["id"]: z for z in view["zones"]}
    assert zones[metered]["state"] == "suspected_loss" and zones[metered]["suspected"][0]["type"] == "water_abnormal_consumption"
    assert zones[empty]["state"] == "unmonitored" and zones[empty]["meters"] == [] and view["unassigned"] is None
    excess = zones[metered]["meters"][0]
    assert excess["unit"] == "L" and excess["quantity"] >= 1900 and excess["span_days"] >= 7     # 3 x 480 + 3 x 180

    result = get(client, site, "score")
    assert result["status"] == "partial" and result["weighting_covered_pct"] == 20
    assert [c["key"] for c in result["components"]] == ["water"] and {"co2", "urgency", "feasibility", "waste"} <= set(result["unavailable"])

    plain = get(client, site, "projections")["resources"][0]
    assert plain["potential"]["quantity_per_year"] == pytest.approx(excess["quantity"] * 365 / excess["span_days"], rel=1e-3)
    assert plain["potential"]["financial"]["currency"] == "INR" and plain["potential"]["emissions"]["status"] == "estimate"
    assert plain["estimated"]["status"] == "insufficient_data"
    assumed = get(client, site, "projections", reduction_pct=50)
    assert assumed["resources"][0]["estimated"]["quantity_per_year"] == pytest.approx(plain["potential"]["quantity_per_year"] / 2, abs=0.2)
    assert assumed["verified"] == []

    compared = get(client, site, "benchmark")
    assert compared["intensity"]["status"] == "ok" and compared["comparison"]["reference_group"] == "Hotel / Hospitality"
    assert compared["comparison"]["water"]["available"] and not compared["comparison"]["energy"]["available"]

    plan = get(client, site, "action-plan")
    ids = [i["signal_id"] for i in plan["items"]]
    assert len(ids) == len(set(ids))        # several abnormal hours of one meter are one finding, with a count
    assert next(i for i in plan["items"] if i["type"] == "water_abnormal_consumption")["occurrences"] >= 3
    item = plan["items"][0]
    assert item["verifiable"] and item["zone_id"] == metered and item["work_order"] is None and item["action"]
    report = client.get("/v1/sites/%s/report" % site).json()
    assert report["comparison"]["reference_group"] == "Hotel / Hospitality"
    assert report["intelligence"]["water"]["baseline_excess"][0]["unit"] == "L"


def test_missing_evidence_is_stated_not_substituted(token_for):
    client = staff(token_for, "ins-empty")
    site = make_site(client, facility_type="custom", timezone="UTC")
    zone(client, site, "Yard")
    assert get(client, site, "loss-map")["zones"][0]["state"] == "unmonitored"
    result = get(client, site, "score")
    assert result["status"] == "insufficient_data" and "score" not in result and result["needs"]
    assert get(client, site, "projections")["status"] == "insufficient_data"
    compared = get(client, site, "benchmark")
    assert compared["intensity"]["status"] == "unavailable" and compared["comparison"]["status"] == "unavailable"
    assert get(client, site, "waste-recovery-view")["status"] == "insufficient_data"
    assert get(client, site, "action-plan")["items"] == []
    off = make_site(client, name="Modules off", facility_type="custom", timezone="UTC", modules=["water"])
    for view in ("score", "benchmark", "waste-recovery-view"):
        assert get(client, off, view)["status"] == "disabled"


def test_collections_feed_the_waste_view_and_only_receipts_are_revenue(token_for):
    client = staff(token_for, "ins-waste")
    site = make_site(client, facility_type="custom", timezone="UTC")
    created = client.post("/v1/waste-recoveries", json=dict(site_id=site, stream="kitchen", material="cardboard", estimated_kg=30)).json()
    before = get(client, site, "waste-recovery-view")
    assert before["totals"] == dict(verified_kg=0, verified_revenue_minor={}, unverified_kg=30, without_quantity=0)
    assert before["records"][0]["guidance"]["category"] and before["records"][0]["mission"] is None
    receipt = dict(receipt_ref="R-1", actual_kg=28, actual_revenue_minor=14000, currency="INR")
    assert client.post("/v1/waste-recoveries/%s/verify" % created["id"], json=receipt).status_code == 200
    after = get(client, site, "waste-recovery-view")
    assert after["totals"]["verified_kg"] == 28 and after["totals"]["verified_revenue_minor"] == {"INR": 14000}
    request_id = after["records"][0]["mission_request_id"]
    mission = client.post("/missions", json=dict(request_id=request_id, material="cardboard", quantity_g=28000, service_pin="600001",
                                                 condition="clean", contaminated=False))
    assert mission.status_code == 200, mission.text
    assert get(client, site, "waste-recovery-view")["records"][0]["mission"]["id"] == mission.json()["id"]


def advance(client, mission, action="advance", **body):
    return client.post("/analysis-missions/%s/steps" % mission["id"], json=dict(version=mission["version"], action=action, **body))


def test_investigation_is_persistent_approved_by_people_and_site_scoped(token_for):
    admin_client, staff_client = staff(token_for, "ins-war"), staff(token_for, "ins-war", "staff")
    site, metered, _, _ = water_site(admin_client)
    body = dict(request_id=str(uuid.uuid4()), goal="resource_review")
    created = staff_client.post("/v1/sites/%s/investigations" % site, json=body)
    assert created.status_code == 200, created.text
    mission = created.json()
    assert mission["state"] == "planned" and mission["result"]["pending"] == ["water"]
    assert staff_client.post("/v1/sites/%s/investigations" % site, json=body).json()["id"] == mission["id"]
    assert staff_client.post("/v1/sites/%s/investigations" % site, json=dict(body, goal="water")).status_code == 409

    # Someone scoped to another site, another tenant or without write access gets nothing, by any route.
    scoped = TestClient(app, headers={"Authorization": token_for("ins-war", "admin", sites=["elsewhere"])})
    other = staff(token_for, "ins-war-other")
    viewer = staff(token_for, "ins-war", "viewer")
    for stranger in (scoped, other):
        assert stranger.get("/v1/sites/%s/investigations" % site).status_code == 404
        assert stranger.get("/v1/sites/%s/loss-map" % site).status_code == 404
        assert stranger.get("/missions/%s" % mission["id"]).status_code == 404
        assert advance(stranger, mission).status_code == 404
        assert stranger.post("/analysis-missions/%s/queue" % mission["id"]).status_code == 404
    assert viewer.post("/v1/sites/%s/investigations" % site, json=body).status_code == 403
    assert advance(viewer, mission).status_code == 403
    assert staff_client.post("/v1/sites/%s/investigations" % site, json=dict(body, extra=1)).status_code == 422

    job = staff_client.post("/analysis-missions/%s/queue" % mission["id"]).json()
    assert scoped.get("/execution-jobs/%s" % job["id"]).status_code == 404
    assert scoped.post("/execution-jobs/%s/run" % job["id"]).status_code == 404
    ran = staff_client.post("/execution-jobs/%s/run" % job["id"])
    assert ran.status_code == 200, ran.text
    mission = ran.json()["mission"]
    assert mission["state"] == "awaiting_approval" and mission["result"]["findings"][0]["zone_id"] == metered
    found = [f["signal_id"] for f in mission["result"]["findings"]]
    assert len(found) == len(set(found))
    assert mission["recorded_inference_attempts"] == 0

    assert advance(staff_client, mission, "approve").status_code == 403
    mission = advance(admin_client, mission, "approve").json()
    assert advance(admin_client, mission, "verify", evidence_ref="note", work_order_id="0" * 32).status_code == 409
    done = advance(admin_client, mission, "verify", evidence_ref="inspection sheet 4").json()
    assert done["state"] == "verified" and "measured_outcome" not in done["result"]
    assert [m["id"] for m in get(admin_client, site, "investigations")["investigations"]] == [done["id"]]


def test_emission_factor_input_is_validated(token_for):
    client = staff(token_for, "ins-factor")
    for bad in (dict(FACTOR[0], unit="kWh"), dict(FACTOR[0], kg_co2e_per_unit=-1), dict(FACTOR[0], source="")):
        response = client.post("/v1/sites", json=dict(name="Bad factor", data_origin="real", config=dict(
            facility_type="custom", timezone="UTC", currency="INR", pin="600001", emission_factors=[bad])))
        assert response.status_code == 422, response.text
