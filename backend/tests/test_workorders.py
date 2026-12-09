"""Maintenance lifecycle, human approval, before/after verification and the separation of financial outcome categories."""
from datetime import datetime, timedelta, timezone

import pytest

from core import monitoring as mon
from tests.facility_fixtures import make_device, make_site, metric, staff
from tests.intel_fixtures import (SCHEDULE, TARIFFS, as_of_time, bulk_history, calibrate, counter, feed, is_open, quarter_hours, site_with)

pytestmark = pytest.mark.usefixtures("bulk_history")
UTC = timezone.utc


def v(order):
    return order["version"]


def step(client, order, action, **body):
    return client.post("/v1/work-orders/%s/%s" % (order["id"], action), json=dict(expected_version=v(order), **body))


def measured_site(client, rate_before=50, rate_after=30, days_ago=12, gap=False, name="Fixture site"):
    """Site with a flow meter whose use drops after a corrective action `days_ago` days back (invented data)."""
    site = make_site(client, name=name, facility_type="custom", timezone="UTC", tariffs=TARIFFS)
    device, token = make_device(client, site, [metric("water", "water_volume", "counter", expected_interval_s=900)])
    calibrate(client, device)
    action_day = (datetime.now(UTC) - timedelta(days=days_ago)).replace(hour=12, minute=0, second=0, microsecond=0)
    end = min(action_day + timedelta(days=8), (datetime.now(UTC) - timedelta(minutes=2)).replace(second=0, microsecond=0))
    series = counter(end, 17, lambda t: rate_before if t < action_day else rate_after)
    if gap:
        series = [(t, x) for t, x in series if not (action_day + timedelta(days=3) <= t < action_day + timedelta(days=4))]
    feed(device, token, "water", "L", series)
    return site, device, action_day


def lifecycle(client, admin_client, site, device, action_day, **order):
    created = client.post("/v1/work-orders", json=dict(site_id=site, title="Replace leaking valve", priority="high", measure_metric="water",
                                                       measure_device_id=device, **order))
    assert created.status_code == 201, created.text
    o = created.json()
    o = step(client, o, "investigate", note="Inspect").json()
    o = step(admin_client, o, "assign", assignee="maintenance-lead").json()
    o = step(client, o, "request-approval").json()
    o = step(admin_client, o, "approve", note="Go ahead").json()
    o = step(client, o, "start").json()
    return o


def complete(client, o, action_day, **extra):
    return step(client, o, "complete", notes="Valve replaced and tested", completed_at=action_day.isoformat(), evidence_refs=["photo-1"], **extra)


def test_full_lifecycle_with_verified_measured_saving(token_for):
    admin_client, staff_client = staff(token_for, "wo-full"), staff(token_for, "wo-full", "staff")
    site, device, action_day = measured_site(admin_client)
    o = lifecycle(staff_client, admin_client, site, device, action_day)
    assert o["status"] == "in_progress" and o["approved_by"] == "fixture-user" and o["assigned_to"] == "maintenance-lead"
    done = complete(staff_client, o, action_day, actual_cost_minor=125000, currency="INR")
    assert done.status_code == 200, done.text
    o = done.json()
    assert o["status"] == "awaiting_verification" and o["completion"]["actual_cost_minor"] == 125000
    assert step(staff_client, o, "verify", days=7).status_code == 403             # verification is an administrator act
    verified = step(admin_client, o, "verify", days=7)
    assert verified.status_code == 200, verified.text
    o = verified.json()
    result = o["verification"]
    assert o["status"] == "verified"
    assert result["before"]["mean_per_day"] == pytest.approx(1200, rel=0.01) and result["after"]["mean_per_day"] == pytest.approx(720, rel=0.01)
    assert result["saved_total"] == pytest.approx(3360, rel=0.02)
    assert result["financial"]["status"] == "evidenced" and result["financial"]["amount_minor"] == pytest.approx(16800, rel=0.02)
    assert "not adjusted" in result["method"]
    detail = admin_client.get("/v1/work-orders/" + o["id"]).json()
    assert [h["to_status"] for h in detail["history"]] == ["finding", "investigating", "assigned", "awaiting_approval", "approved", "in_progress", "awaiting_verification", "verified"]
    assert {x["category"] for x in detail["outcomes"]} == {"actual_expense", "verified_saving"}
    saving = next(x for x in detail["outcomes"] if x["category"] == "verified_saving")
    assert saving["verified"] is True and saving["unit"] == "L"
    # categories stay separate and are never summed; a projection for this order is superseded by the measured result
    admin_client.post("/v1/outcomes", json=dict(site_id=site, work_order_id=o["id"], category="projected_benefit", resource="water", amount_minor=99999, currency="INR",
                                                basis="Pre-work estimate by staff", period_start="2026-01-01", period_end="2026-01-31"))
    ledger = admin_client.get("/v1/sites/%s/outcomes" % site).json()
    assert set(ledger["totals_minor_by_category"]) == {"actual_expense", "verified_saving"}
    assert "projected_benefit" not in ledger["totals_minor_by_category"]
    assert step(admin_client, o, "verify", days=7).status_code == 409             # already verified; no double counting
    assert step(admin_client, o, "close").json()["status"] == "closed"


def test_verification_waits_for_a_complete_after_period_and_complete_days(token_for):
    admin_client = staff(token_for, "wo-wait")
    site, device, action_day = measured_site(admin_client, days_ago=3)
    o = lifecycle(admin_client, admin_client, site, device, action_day)
    o = complete(admin_client, o, action_day).json()
    early = step(admin_client, o, "verify", days=7).json()
    assert early["status"] == "insufficient_data" and "not complete" in early["reason"]
    assert admin_client.get("/v1/work-orders/" + o["id"]).json()["status"] == "awaiting_verification"
    site2, device2, day2 = measured_site(admin_client, gap=True, name="Gap site")
    o2 = lifecycle(admin_client, admin_client, site2, device2, day2)
    o2 = complete(admin_client, o2, day2).json()
    result = step(admin_client, o2, "verify", days=7).json()
    assert result["status"] == "insufficient_data" and result["missing_after"]


def test_no_measured_reduction_is_not_reported_as_a_saving(token_for):
    client = staff(token_for, "wo-nosave")
    site, device, action_day = measured_site(client, rate_before=30, rate_after=50)
    o = lifecycle(client, client, site, device, action_day)
    o = complete(client, o, action_day).json()
    o = step(client, o, "verify", days=7).json()
    assert o["verification"]["saved_per_day"] < 0 and o["verification"]["financial"]["status"] == "not_available"
    outcomes = client.get("/v1/work-orders/" + o["id"]).json()["outcomes"]
    assert not [x for x in outcomes if x["category"] == "verified_saving"]


def test_transitions_versions_and_roles_are_enforced(token_for):
    admin_client, staff_client, viewer = staff(token_for, "wo-rules"), staff(token_for, "wo-rules", "staff"), staff(token_for, "wo-rules", "viewer")
    site = make_site(admin_client, facility_type="custom", timezone="UTC")
    assert viewer.post("/v1/work-orders", json=dict(site_id=site, title="x")).status_code == 403
    o = staff_client.post("/v1/work-orders", json=dict(site_id=site, title="Check pump")).json()
    assert o["status"] == "finding" and o["evidence"]["source"] == "manual"
    assert step(staff_client, o, "start").status_code == 409                       # cannot skip approval
    assert step(admin_client, o, "approve").status_code == 409
    assert staff_client.post("/v1/work-orders/%s/assign" % o["id"], json=dict(expected_version=1, assignee="a")).status_code == 403
    assigned = step(admin_client, o, "assign", assignee="tech").json()
    stale = step(admin_client, o, "cancel")                                        # still carries the old version
    assert stale.status_code == 409 and "changed" in stale.json()["detail"]
    assert step(staff_client, assigned, "request-approval").status_code == 200
    unassigned = staff_client.post("/v1/work-orders", json=dict(site_id=site, title="Other")).json()
    assert step(staff_client, unassigned, "request-approval").status_code == 409
    assert staff(token_for, "wo-rules-b").get("/v1/work-orders/" + o["id"]).status_code == 404
    assert staff(token_for, "wo-rules-b").get("/v1/work-orders").json()["work_orders"] == []
    assert admin_client.get("/v1/work-orders", params=dict(status="bogus")).status_code == 422
    assert staff_client.post("/v1/work-orders", json=dict(site_id=site, title="y", asset_id="nope")).status_code == 404
    other_site = staff(token_for, "wo-rules-b")
    foreign = make_site(other_site, facility_type="custom", timezone="UTC")
    assert staff_client.post("/v1/work-orders", json=dict(site_id=foreign, title="z")).status_code == 404


def test_work_order_from_alert_freezes_evidence_and_is_idempotent(token_for):
    client = staff(token_for, "wo-alert")
    site = make_site(client, facility_type="custom", timezone="UTC")
    now = datetime.now(UTC)
    from tests.test_monitoring import hit, reconcile
    reconcile("wo-alert", site, now, hit(severity="critical"))
    alert = client.get("/v1/monitoring/alerts", params=dict(site_id=site)).json()["alerts"][0]
    first = client.post("/v1/work-orders", json=dict(site_id=site, title="From alert", alert_id=alert["id"])).json()
    again = client.post("/v1/work-orders", json=dict(site_id=site, title="Duplicate", alert_id=alert["id"])).json()
    assert first["id"] == again["id"] and first["evidence"]["source"] == "alert" and first["evidence"]["evidence"] == dict(value=1)
    reconcile("wo-alert", site, now + timedelta(minutes=5), hit(severity="critical"))
    assert client.get("/v1/work-orders/" + first["id"]).json()["evidence"]["captured_at"] == first["evidence"]["captured_at"]
    detail = client.get("/v1/monitoring/alerts/" + alert["id"]).json()
    assert detail["work_order_id"] == first["id"] and "work_order_created" in {e["action"] for e in detail["history"]}


def test_projections_need_evidence_and_costs_need_currency(token_for):
    client = staff(token_for, "wo-proj")
    site = make_site(client, facility_type="custom", timezone="UTC")
    body = dict(site_id=site, category="avoided_cost", resource="water", amount_minor=1000, currency="INR", basis="Estimated leak volume", period_start="2026-02-01", period_end="2026-02-07")
    assert client.post("/v1/outcomes", json=body).status_code == 201
    assert client.post("/v1/outcomes", json=body).status_code == 409                 # identical period is not counted twice
    assert client.post("/v1/outcomes", json=dict(body, currency=None, period_start="2026-03-01", period_end="2026-03-02")).status_code == 422
    assert client.post("/v1/outcomes", json=dict(body, category="verified_saving")).status_code == 422   # cannot be asserted by hand
    ledger = client.get("/v1/sites/%s/outcomes" % site).json()
    assert ledger["totals_minor_by_category"] == {"avoided_cost": {"INR": 1000}} and "never combined" in ledger["note"]


def test_waste_recovery_separates_estimates_from_receipted_outcomes(token_for):
    admin_client, staff_client = staff(token_for, "wo-waste"), staff(token_for, "wo-waste", "staff")
    site = make_site(admin_client, facility_type="hotel", timezone="UTC", pin="600001")
    plan = staff_client.post("/v1/waste-recoveries", json=dict(site_id=site, stream="Kitchen cooking oil", material="Used cooking oil", estimated_kg=120,
                                                               estimated_value_minor=500000, estimate_basis="Staff estimate, no quotation yet",
                                                               collector="Local collector", scheduled_for="2026-12-20T09:00:00+05:30")).json()
    assert plan["status"] == "scheduled" and plan["actual"] is None and plan["estimate"]["kind"] == "estimate_not_verified"
    assert staff_client.post("/v1/waste-recoveries", json=dict(site_id=site, stream="s", material="m", estimated_value_minor=5)).status_code == 422
    body = dict(receipt_ref="REC-2026-0012", actual_kg=96.5, actual_revenue_minor=410000, currency="INR")
    assert staff_client.post("/v1/waste-recoveries/%s/verify" % plan["id"], json=body).status_code == 403
    done = admin_client.post("/v1/waste-recoveries/%s/verify" % plan["id"], json=body).json()
    assert done["status"] == "verified" and done["actual"]["kg"] == 96.5 and done["estimate"]["kg"] == 120
    assert admin_client.post("/v1/waste-recoveries/%s/verify" % plan["id"], json=body).status_code == 409
    ledger = admin_client.get("/v1/sites/%s/outcomes" % site).json()
    assert ledger["totals_minor_by_category"] == {"waste_recovery_revenue": {"INR": 410000}}
    assert staff(token_for, "wo-waste-b").get("/v1/waste-recoveries").json()["recoveries"] == []


def test_each_receipt_and_each_site_projection_is_its_own_outcome(token_for):
    """The uniqueness rule used to ignore the site and the recovery: one verified receipt per tenant per day."""
    client = staff(token_for, "wo-many")
    first, second = (make_site(client, name="Many %s" % n, facility_type="hotel", timezone="UTC", pin="600001") for n in ("one", "two"))
    for n, site in enumerate((first, first, second)):
        plan = client.post("/v1/waste-recoveries", json=dict(site_id=site, stream="dry", material="cardboard")).json()
        done = client.post("/v1/waste-recoveries/%s/verify" % plan["id"], json=dict(receipt_ref="R-%d" % n, actual_kg=10, actual_revenue_minor=100, currency="INR"))
        assert done.status_code == 200, done.text
    assert client.get("/v1/sites/%s/outcomes" % first).json()["totals_minor_by_category"] == {"waste_recovery_revenue": {"INR": 200}}
    assert client.get("/v1/sites/%s/outcomes" % second).json()["totals_minor_by_category"] == {"waste_recovery_revenue": {"INR": 100}}
    projection = dict(category="projected_benefit", resource="water", amount_minor=500, currency="INR", period_start="2026-11-01", period_end="2026-11-30", basis="quotation")
    answers = [client.post("/v1/outcomes", json=dict(projection, site_id=s)) for s in (first, second, first)]
    assert [a.status_code for a in answers] == [201, 201, 409], [a.text for a in answers]
    assert all(o["work_order_id"] is None for o in client.get("/v1/sites/%s/outcomes" % first).json()["outcomes"])


def test_physical_control_is_disabled_by_default(token_for):
    policy = staff(token_for, "wo-ctrl").get("/v1/control-policy").json()
    assert policy["physical_control"] == "disabled"
    from main import app
    paths = set(app.openapi()["paths"])      # works across FastAPI versions (newer ones nest included routers)
    assert not [p for p in paths if "actuat" in p or p.endswith("/control") and p.startswith("/v1")]
