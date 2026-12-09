"""Background jobs ask the server again whether the member who queued them still has access.

A job outlives the identity token it was queued under, so revoking a member (organization-wide or for one site) must stop their
queued and running user-initiated jobs, leave an auditable record, and fail closed when the check cannot be answered.
System monitoring has no initiating member and is not affected.
"""
from datetime import datetime, timezone
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from core import access, monitoring, recovery, reports
from core.database import AccessAudit, engine
from core.execution_queue import ExecutionJob
from core.recovery import Mission, execute_investigation
from main import app
from tests.facility_fixtures import make_site

UTC = timezone.utc


@pytest.fixture
def org(token_for):
    tenant = "jobauth-" + uuid4().hex[:8]

    def client(role, subject, sites="*", tenant=tenant):
        return TestClient(app, headers={"Authorization": token_for(tenant, role, subject, sites)})

    owner = client("admin", "owner")
    one, two = make_site(owner, name="One", facility_type="custom"), make_site(owner, name="Two", facility_type="custom")
    return dict(tenant=tenant, owner=owner, one=one, two=two, client=client,
                member=client("staff", "member", [one]), wide=client("staff", "wide-member"))


def upload_mission(client):
    report = client.post("/analyze/upload", data={"manual_water_liters": 10, "manual_water_period": "daily"}).json()
    return client.post("/analysis-missions", json={"goal": "resource_review", "request_id": str(uuid4()), "analysis_id": report["analysis_id"]}).json()


def site_mission(client, site):
    made = client.post("/v1/sites/%s/investigations" % site, json=dict(request_id=str(uuid4()), goal="resource_review"))
    assert made.status_code < 300, made.text
    return made.json()


def queue(client, mission):
    response = client.post("/analysis-missions/%s/queue" % mission["id"])
    assert response.status_code == 200, response.text
    return response.json()


def revoke(owner, subject, site=None, reason="left the organization"):
    response = owner.post("/v1/access-revocations", json=dict(subject=subject, site_id=site, reason=reason))
    assert response.status_code == 201, response.text
    return response.json()


def job_row(job_id):
    with Session(engine) as db:
        row = db.get(ExecutionJob, job_id)
        return row.status, row.error


def mission_row(mission_id):
    with Session(engine) as db:
        row = db.get(Mission, mission_id)
        return row.state, [e["action"] for e in row.events]


def audit(tenant, subject):
    with Session(engine) as db:
        return [a.action for a in db.scalars(select(AccessAudit).where(AccessAudit.tenant == tenant, AccessAudit.subject == subject))]


# ------------------------------------------------------------------------------------- investigations
def test_a_queued_job_is_refused_after_the_organization_revokes_the_member(org):
    mission = upload_mission(org["wide"])
    job = queue(org["wide"], mission)
    before = mission_row(mission["id"])
    revoke(org["owner"], "wide-member")
    result = execute_investigation(org["tenant"], job["id"])
    assert result["execution_status"] == "cancelled" and result["completed_steps"] == 0
    status, error = job_row(job["id"])
    assert status == "cancelled" and "withdrawn" in error
    state, actions = mission_row(mission["id"])
    assert state == "cancelled" and actions == [*before[1], "refused"]                 # nothing was investigated
    assert "job_refused_revoked" in audit(org["tenant"], "wide-member")
    assert "access_revoked" in audit(org["tenant"], "owner")


def test_the_same_job_runs_for_a_member_who_still_has_access(org):
    job = queue(org["wide"], upload_mission(org["wide"]))
    result = execute_investigation(org["tenant"], job["id"])
    assert result["execution_status"] != "cancelled" and result["completed_steps"] >= 1
    assert job_row(job["id"])[0] != "cancelled"


def test_a_running_job_stops_at_the_next_checkpoint_after_the_revocation(org, monkeypatch):
    mission = upload_mission(org["wide"])
    job = queue(org["wide"], mission)
    original, calls = recovery._analysis_step, []

    def step_then_revoke(*args, **kwargs):
        calls.append(1)
        if len(calls) == 2:                                   # the member is withdrawn while the job is running
            revoke(org["owner"], "wide-member")
        return original(*args, **kwargs)

    monkeypatch.setattr(recovery, "_analysis_step", step_then_revoke)
    result = execute_investigation(org["tenant"], job["id"])
    assert len(calls) == 2, "a step committed after the revocation"
    assert result["execution_status"] == "cancelled"
    state, actions = mission_row(mission["id"])
    assert state == "cancelled" and actions[-1] == "refused" and len([a for a in actions if a != "refused"]) >= 2
    assert job_row(job["id"])[0] == "cancelled"


def test_a_site_revocation_stops_jobs_for_that_site_only(org):
    mine = site_mission(org["member"], org["one"])
    job = queue(org["member"], mine)
    revoke(org["owner"], "member", site=org["two"])                       # another site: no effect
    assert execute_investigation(org["tenant"], job["id"])["execution_status"] != "cancelled"
    again = queue(org["member"], site_mission(org["member"], org["one"]))
    revoke(org["owner"], "member", site=org["one"])                       # removed from the site they queued for
    assert execute_investigation(org["tenant"], again["id"])["execution_status"] == "cancelled"
    assert job_row(again["id"])[0] == "cancelled"


def test_an_organization_revocation_covers_every_site(org):
    queued = queue(org["member"], site_mission(org["member"], org["one"]))
    revoke(org["owner"], "member")
    assert execute_investigation(org["tenant"], queued["id"])["execution_status"] == "cancelled"


def test_a_revocation_applies_only_to_its_own_member_and_organization(org):
    other_tenant = "jobauth-other-" + uuid4().hex[:6]
    other = org["client"]("staff", "wide-member", tenant=other_tenant)
    foreign = queue(other, upload_mission(other))
    colleague = org["client"]("staff", "colleague")
    own = queue(colleague, upload_mission(colleague))
    revoke(org["owner"], "wide-member")                                     # same subject name in another organization; a different member
    assert execute_investigation(other_tenant, foreign["id"])["execution_status"] != "cancelled"
    assert execute_investigation(org["tenant"], own["id"])["execution_status"] != "cancelled"


def test_a_revoked_member_cannot_queue_new_work_and_a_lifted_revocation_does_not_revive_old_jobs(org):
    old = queue(org["wide"], upload_mission(org["wide"]))
    record = revoke(org["owner"], "wide-member")
    assert org["wide"].post("/analysis-missions/%s/queue" % upload_mission(org["wide"])["id"]).status_code == 403
    lifted = org["owner"].post("/v1/access-revocations/%s/lift" % record["id"])
    assert lifted.status_code == 200 and lifted.json()["lifted_at"]
    fresh = queue(org["wide"], upload_mission(org["wide"]))                 # allowed again
    assert execute_investigation(org["tenant"], fresh["id"])["execution_status"] != "cancelled"
    assert execute_investigation(org["tenant"], old["id"])["execution_status"] == "cancelled"      # queued under the withdrawn access
    assert "access_restored" in audit(org["tenant"], "owner")


def test_the_job_fails_closed_when_access_cannot_be_checked(org, monkeypatch):
    mission = upload_mission(org["wide"])
    job = queue(org["wide"], mission)
    before = mission_row(mission["id"])

    def broken(*args, **kwargs):
        raise OperationalError("select", {}, Exception("database unavailable"))

    monkeypatch.setattr(recovery, "ensure_active", broken)
    with pytest.raises(Exception) as raised:
        execute_investigation(org["tenant"], job["id"])
    assert getattr(raised.value, "status_code", 503) == 503
    assert mission_row(mission["id"]) == before                              # nothing ran or was committed
    assert job_row(job["id"])[0] in ("retry", "failed")


# ------------------------------------------------------------------------------------- reports
def request_report(client, site):
    response = client.post("/v1/sites/%s/report-jobs" % site, json={})
    assert response.status_code == 202, response.text
    return response.json()["id"]


def report_state(client, job):
    return client.get("/v1/report-jobs/%s" % job).json()


def test_a_queued_report_is_refused_after_the_member_is_removed_from_its_site(org):
    kept, refused = request_report(org["owner"], org["two"]), request_report(org["member"], org["one"])
    revoke(org["owner"], "member", site=org["one"])
    reports.process_report_jobs(limit=500)
    assert report_state(org["owner"], kept)["status"] == "done"
    state = report_state(org["owner"], refused)
    assert state["status"] == "refused" and state["download"] is None and "withdrawn" in state["error"]
    assert org["owner"].get("/v1/report-jobs/%s/result" % refused).status_code == 409
    assert "report_refused_revoked" in audit(org["tenant"], "member")


def test_a_report_is_not_stored_when_access_is_withdrawn_while_it_is_built(org, monkeypatch):
    job = request_report(org["wide"], org["one"])
    original = reports.build_report

    def build_then_revoke(db, *args, **kwargs):
        built = original(db, *args, **kwargs)
        db.add(access.AccessRevocation(id=uuid4().hex, tenant=org["tenant"], subject="wide-member", reason="left", revoked_by="owner"))
        db.commit()                                                         # withdrawn after the numbers were computed, before they are stored
        return built

    monkeypatch.setattr(reports, "build_report", build_then_revoke)
    reports.process_report_jobs(limit=500)
    with Session(engine) as db:
        row = db.get(reports.ReportJob, job)
        assert row.status == "refused" and row.result is None


def test_a_revoked_member_cannot_request_a_report_for_the_revoked_scope_only(org):
    revoke(org["owner"], "member", site=org["one"])
    assert org["member"].post("/v1/sites/%s/report-jobs" % org["one"], json={}).status_code == 403


def test_system_monitoring_continues_while_a_member_is_revoked(org):
    revoke(org["owner"], "member")
    revoke(org["owner"], "wide-member")
    result = monitoring.run_site(org["tenant"], org["one"], force=True)
    assert not result.get("skipped") and result.get("status", "ok") != "refused"
    with Session(engine) as db:
        runs = db.scalars(select(monitoring.MonRun).where(monitoring.MonRun.tenant == org["tenant"], monitoring.MonRun.site_id == org["one"])).all()
        assert runs and all(run.status != "refused" for run in runs)


# ------------------------------------------------------------------------------------- administration
def test_only_an_organization_administrator_manages_revocations_and_they_are_scoped(org, token_for):
    body = dict(subject="x-member", reason="left")
    for name in ("member", "wide"):
        assert org[name].post("/v1/access-revocations", json=body).status_code == 403
        assert org[name].get("/v1/access-revocations").status_code == 403
    site_admin = org["client"]("admin", "site-admin", [org["one"]])
    assert site_admin.post("/v1/access-revocations", json=body).status_code == 403
    assert org["owner"].post("/v1/access-revocations", json=dict(body, site_id="nosuchsite")).status_code == 404
    assert org["owner"].post("/v1/access-revocations", json=dict(body, extra=1)).status_code == 422
    record = revoke(org["owner"], "x-member")
    assert [r["id"] for r in org["owner"].get("/v1/access-revocations").json()["revocations"]] == [record["id"]]
    elsewhere = org["client"]("admin", "owner", tenant="jobauth-lookalike-" + uuid4().hex[:6])
    assert elsewhere.get("/v1/access-revocations").json()["revocations"] == []
    assert elsewhere.post("/v1/access-revocations/%s/lift" % record["id"]).status_code == 404


def test_the_record_is_what_is_consulted_not_the_queued_entry(org):
    """A job entry names its initiator, but the server's own record decides."""
    job = queue(org["wide"], upload_mission(org["wide"]))
    with Session(engine) as db:
        assert not access.is_revoked(db, org["tenant"], "wide-member", None, datetime.now(UTC))
    revoke(org["owner"], "wide-member")
    with Session(engine) as db:
        assert access.is_revoked(db, org["tenant"], "wide-member", None, datetime.now(UTC))
        assert not access.is_revoked(db, org["tenant"], "somebody-else", None, datetime.now(UTC))
    assert job_row(job["id"])[0] == "queued"
