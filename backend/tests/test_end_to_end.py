"""End-to-end scenarios on isolated simulated facilities: configuration -> virtual hardware -> authenticated ingestion ->
anomaly -> monitoring alert -> work order -> evidence-backed report. Nothing here is evidence of physical hardware."""
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from core import monitoring as mon
from scripts.simulator import ClientTransport, Fault, PROFILES, Simulator, last_local
from tests.facility_fixtures import staff
from tests.intel_fixtures import bulk_history

pytestmark = pytest.mark.usefixtures("bulk_history")
UTC = timezone.utc
SCENARIOS = {  # profile -> (injected fault, alert/finding types that may legitimately result)
    "university": ("leak", {"threshold", "water_continuous_off_hours_flow", "water_abnormal_consumption"}),
    "apartment": ("tank_overflow", {"threshold", "tank_overflow_risk"}),
    "hotel": ("pump_runtime", {"threshold", "pump_abnormal_runtime"}),
    "custom": ("high_power", {"threshold", "energy_abnormal_load", "energy_unscheduled_usage"}),
}


@pytest.mark.parametrize("profile", list(SCENARIOS))
def test_facility_scenario(token_for, profile):
    fault_name, accepted_types = SCENARIOS[profile]
    tenant = "e2e-" + profile
    admin, reviewer = staff(token_for, tenant), staff(token_for, tenant, "staff")
    tz = PROFILES[profile]["config"]["timezone"]
    end = last_local(3, 40, tz) - timedelta(days=1)
    begin = end - timedelta(hours=72)
    simulator = Simulator(ClientTransport(admin), {"Authorization": token_for(tenant, "admin")}, seed=21)
    sim = simulator.start(profile, begin, 300)
    report = simulator.run(sim, begin, end, 300, [Fault(fault_name, end - timedelta(hours=4), end + timedelta(hours=1), {})])
    assert report["physical_integration_verified"] is False
    assert sum(d["accepted"] for d in report["devices"].values()) > 1000

    # 1-3. The site exists purely from configuration; devices authenticated through the real interface.
    site = admin.get("/v1/sites/%s" % sim.id).json()
    assert site["data_origin"] == "simulated" and site["config"]["facility_type"] == PROFILES[profile]["config"]["facility_type"]
    devices = admin.get("/v1/devices", params=dict(site_id=sim.id)).json()
    assert devices and all(d["simulated"] for d in devices)

    # 4. The anomaly is detected by deterministic monitoring (no AI involved) and persisted.
    outcome = mon.run_site(tenant, sim.id, end, "e2e")
    assert outcome["status"] == "done" and outcome["opened"] >= 1
    alerts = admin.get("/v1/monitoring/alerts", params=dict(site_id=sim.id, status="active", limit=200)).json()["alerts"]
    assert alerts and all(a["data_origin"] == "simulated" for a in alerts)
    expected = [a for a in alerts if a["type"] in accepted_types]
    assert expected, sorted({a["type"] for a in alerts})
    chosen = next((a for a in expected if a["severity"] == "critical"), expected[0])
    assert admin.get("/v1/monitoring/notifications", params=dict(site_id=sim.id)).json()["unread"] >= 1

    # 5. A work order carries the original evidence through investigation, assignment, human approval and completion.
    measured = next((d for d in devices for m in d["metrics"] if m["quantity"] in ("water_volume", "electricity_energy") and m["kind"] == "counter"), None)
    body = dict(site_id=sim.id, title="Investigate " + chosen["title"][:80], alert_id=chosen["id"], priority="high")
    if measured:
        body.update(measure_device_id=measured["id"], measure_metric=next(m["key"] for m in measured["metrics"] if m["quantity"] in ("water_volume", "electricity_energy")))
    order = reviewer.post("/v1/work-orders", json=body)
    assert order.status_code == 201, order.text
    order = order.json()
    assert order["evidence"]["source"] == "alert" and order["data_origin"] == "simulated"
    for client, action, extra in ((reviewer, "investigate", {}), (admin, "assign", dict(assignee="maintenance-lead")), (reviewer, "request-approval", {}),
                                  (admin, "approve", {}), (reviewer, "start", {})):
        order = client.post("/v1/work-orders/%s/%s" % (order["id"], action), json=dict(expected_version=order["version"], **extra)).json()
    assert order["status"] == "in_progress" and order["approved_by"]
    order = reviewer.post("/v1/work-orders/%s/complete" % order["id"], json=dict(
        expected_version=order["version"], notes="Simulated corrective action recorded for the scenario", completed_at=datetime.now(UTC).isoformat())).json()
    assert order["status"] == "awaiting_verification"
    if order["measure"]:
        pending = admin.post("/v1/work-orders/%s/verify" % order["id"], json=dict(expected_version=order["version"], days=7)).json()
        assert pending["status"] == "insufficient_data"          # no after-period yet: nothing is invented
    assert admin.get("/v1/monitoring/alerts/" + chosen["id"]).json()["work_order_id"] == order["id"]

    # 6. The report is computed from the stored evidence and labelled as simulated.
    local_end = end.astimezone(ZoneInfo(tz)).date()
    result = admin.get("/v1/sites/%s/report" % sim.id, params=dict(start=(local_end - timedelta(days=2)).isoformat(), end=local_end.isoformat()))
    assert result.status_code == 200, result.text
    r = result.json()
    assert r["banner"].startswith("SIMULATED DATA") and r["site"]["data_origin"] == "simulated"
    assert r["consumption"]["meters"] and all(m["data_origin"] == "simulated" for m in r["consumption"]["meters"])
    assert all(0 <= m["completeness"] <= 1 for m in r["consumption"]["meters"])
    assert r["alerts"]["total"] >= 1 and r["work_orders"]["total"] == 1 and len(r["limitations"]) == 3
    assert r["outcomes"]["totals_minor_by_category"] == {}      # no savings are claimed without a verified measurement
    assert {d["id"] for d in r["devices"]} == {d["id"] for d in devices}


def test_report_rules(token_for):
    client = staff(token_for, "e2e-rules")
    site = client.post("/v1/sites", json=dict(name="Rules site", config=dict(facility_type="custom", timezone="UTC", currency="INR", pin="600001"))).json()["id"]
    assert client.get("/v1/sites/%s/report" % site).status_code == 200
    today = datetime.now(UTC).date()
    assert client.get("/v1/sites/%s/report" % site, params=dict(start=today.isoformat(), end=today.isoformat())).status_code == 422
    assert client.get("/v1/sites/%s/report" % site, params=dict(start="2020-01-01", end="2020-12-31")).status_code == 422
    assert staff(token_for, "e2e-rules-b").get("/v1/sites/%s/report" % site).status_code == 404
