"""Self-service organization onboarding: verified email, one organization per account, transactional capacity, kill switch,
database-authoritative membership, tenant isolation and rollback. Every identity here is synthetic."""
import os
import threading
import time
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from google.auth import crypt, jwt
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from core import onboarding, ratelimit
from core.database import AccessAudit, engine
from core.onboarding import OrgMember, Organization, PlatformSetting
from main import app
from tests.facility_fixtures import make_site

POSTGRES = os.environ.get("REGEN_TEST_POSTGRES") == "1"


@pytest.fixture
def mint(signing_key):
    def issue(subject=None, email=None, verified=True, tenant=None, role=None, sites="*", source=None, meta=None):
        now = int(time.time())
        subject = subject or "user-" + uuid4().hex[:10]
        metadata = {"provider": "email", "regen_email_verified": verified}
        if tenant:
            metadata.update(tenant_id=tenant, regen_role=role or "admin", regen_sites=sites)
        if source:
            metadata["regen_source"] = source
        metadata.update(meta or {})
        payload = dict(iss="fixture-issuer", aud="fixture-audience", sub=subject, exp=now + 600, iat=now,
                       email=email or subject + "@example.org", app_metadata=metadata)
        return subject, "Bearer " + jwt.encode(crypt.RSASigner(signing_key), payload).decode()
    return issue


def client(token=None, address=None):
    return TestClient(app, headers={"Authorization": token} if token else {}, **({"client": (address, 1000)} if address else {}))


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    """The database is shared by the whole test session: start and finish with no organizations or switches."""
    def wipe():
        with Session(engine) as db, db.begin():
            for model in (OrgMember, Organization, PlatformSetting):
                db.execute(delete(model))
        onboarding.forget_membership_cache()
    wipe()
    monkeypatch.setenv("REGEN_SELF_SERVE_ORGS", "1")
    monkeypatch.setenv("REGEN_MAX_ORGANIZATIONS", "25")
    yield
    wipe()


def organizations():
    with Session(engine) as db:
        return db.scalar(select(func.count()).select_from(Organization)), db.scalar(select(func.count()).select_from(OrgMember))


def register(token, name="Synthetic Estates"):
    return client(token).post("/v1/organizations", json=dict(name=name))


# ---------------------------------------------------------------------------------------------- verified email, one organization
def test_an_unverified_email_cannot_create_an_organization(mint):
    for verified in (False, None):
        subject, token = mint(verified=verified)
        response = register(token)
        assert response.status_code == 403 and "verified" in response.json()["detail"]
        assert client(token).get("/v1/onboarding").status_code == 403
    assert organizations() == (0, 0)


def test_no_token_and_forged_tokens_cannot_reach_onboarding(mint):
    assert client().post("/v1/organizations", json=dict(name="No Token")).status_code == 401
    assert client().get("/v1/onboarding").status_code == 401
    assert client("Bearer not.a.token").post("/v1/organizations", json=dict(name="Junk Token")).status_code == 401
    assert organizations() == (0, 0)


def test_a_verified_person_without_an_organization_completes_onboarding(mint):
    subject, token = mint()
    assert client(token).get("/v1/onboarding").json() == dict(registration="open", organization=None)
    created = register(token, "  Synthetic   Estates  ")
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["name"] == "Synthetic Estates" and body["role"] == "admin" and body["id"].startswith("org-")
    assert organizations() == (1, 1)
    with Session(engine) as db:
        member = db.get(OrgMember, (body["id"], subject))
        assert member.role == "admin" and member.sites == "*" and member.revoked_at is None
        assert db.scalar(select(func.count()).select_from(AccessAudit).where(AccessAudit.tenant == body["id"], AccessAudit.action == "org_created")) == 1
    state = client(token).get("/v1/onboarding").json()
    assert state["organization"] == dict(id=body["id"], name="Synthetic Estates", role="admin")


@pytest.mark.parametrize("name", ["", "A", "x" * 81, "<script>alert(1)</script>", "Name\x00Null", "   "])
def test_invalid_organization_names_are_rejected_and_create_nothing(mint, name):
    _, token = mint()
    assert register(token, name).status_code == 422
    assert organizations() == (0, 0)


def test_a_second_organization_for_the_same_account_is_rejected(mint):
    _, token = mint()
    first = register(token, "First Estates")
    second = register(token, "Second Estates")
    assert first.status_code == 201 and second.status_code == 409
    assert second.json()["detail"]["organization"]["id"] == first.json()["id"]      # an interrupted client can recover from this
    assert organizations() == (1, 1)


def test_the_created_organization_is_a_database_row_not_a_token_claim(mint):
    """The caller's current token has no tenant claim, so it still reaches no organization data until the token is refreshed."""
    _, token = mint()
    assert register(token).status_code == 201
    assert client(token).get("/v1/sites").status_code == 401


# ---------------------------------------------------------------------------------------------- capacity
def test_capacity_is_enforced_and_reported_clearly(mint, monkeypatch):
    monkeypatch.setenv("REGEN_MAX_ORGANIZATIONS", "2")
    assert [register(mint()[1], "Org %d" % i).status_code for i in range(2)] == [201, 201]
    _, token = mint()
    assert client().get("/v1/registration").json() == dict(registration="full")
    refused = register(token, "Third Org")
    assert refused.status_code == 503 and "capacity" in refused.json()["detail"]["message"].lower()
    assert refused.headers["Retry-After"] == "3600"
    assert organizations() == (2, 2)
    monkeypatch.setenv("REGEN_MAX_ORGANIZATIONS", "3")                  # the cap is a deployment setting
    assert register(token, "Third Org").status_code == 201


def test_concurrent_registrations_cannot_exceed_the_cap(mint, monkeypatch):
    monkeypatch.setenv("REGEN_MAX_ORGANIZATIONS", "3")
    tokens = [mint()[1] for _ in range(10)]
    barrier, statuses = threading.Barrier(len(tokens)), []

    def go(token, number):
        http = client(token, address="198.51.100.%d" % (number + 1))
        barrier.wait()
        statuses.append(http.post("/v1/organizations", json=dict(name="Race %d" % number)).status_code)
    threads = [threading.Thread(target=go, args=(t, i)) for i, t in enumerate(tokens)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert sorted(statuses) == [201] * 3 + [503] * 7, statuses
    assert organizations() == (3, 3)


def test_concurrent_requests_for_one_account_create_exactly_one_organization(mint):
    _, token = mint()
    barrier, statuses = threading.Barrier(6), []

    def go(number):
        http = client(token, address="198.51.100.%d" % (number + 50))
        barrier.wait()
        statuses.append(http.post("/v1/organizations", json=dict(name="Same Account")).status_code)
    threads = [threading.Thread(target=go, args=(i,)) for i in range(6)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert sorted(statuses) == [201] + [409] * 5, statuses
    assert organizations() == (1, 1)


def test_creation_is_rate_limited_per_address_and_per_account(mint, monkeypatch):
    monkeypatch.setattr(ratelimit.limiter, "enabled", True)
    monkeypatch.setenv("REGEN_ORG_CREATES_PER_MIN", "2")
    address = "203.0.113.%d" % (uuid4().int % 200 + 1)
    results = [client(mint()[1], address).post("/v1/organizations", json=dict(name="Burst %d" % i)).status_code for i in range(5)]
    assert 429 in results, results
    _, token = mint()
    again = [client(token, "203.0.113.%d" % (uuid4().int % 200 + 1)).post("/v1/organizations", json=dict(name="Same")).status_code for _ in range(6)]
    assert again[:3] == [201, 409, 409] and 429 in again[3:], again


# ---------------------------------------------------------------------------------------------- kill switch
def test_registration_is_closed_unless_a_deployment_turns_it_on(mint, monkeypatch):
    monkeypatch.delenv("REGEN_SELF_SERVE_ORGS")
    assert client().get("/v1/registration").json() == dict(registration="closed")
    refused = register(mint()[1])
    assert refused.status_code == 503 and "closed" in refused.json()["detail"]["message"].lower()
    assert organizations() == (0, 0)


def test_the_kill_switch_takes_effect_immediately_without_restart(mint):
    _, token = mint()
    assert client().get("/v1/registration").json() == dict(registration="open")
    onboarding.set_registration("closed")                         # the operator command: a database row, no environment change
    assert client().get("/v1/registration").json() == dict(registration="closed")
    assert register(token).status_code == 503 and organizations() == (0, 0)
    onboarding.set_registration("open")
    assert client().get("/v1/registration").json() == dict(registration="open")
    assert register(token).status_code == 201


def test_registration_status_is_public_and_reveals_no_counts(mint):
    body = client().get("/v1/registration")
    assert body.status_code == 200 and set(body.json()) == {"registration"}


# ---------------------------------------------------------------------------------------------- failed creation
def test_a_failure_while_creating_leaves_no_organization_membership_or_audit_row(mint, monkeypatch):
    _, token = mint()
    real = onboarding.OrgMember

    class Exploding:
        def __init__(self, **_):
            raise RuntimeError("injected failure after the organization was staged")
    with Session(engine) as db:
        audited = db.scalar(select(func.count()).select_from(AccessAudit).where(AccessAudit.action == "org_created"))
    monkeypatch.setattr(onboarding, "OrgMember", Exploding)
    with pytest.raises(RuntimeError, match="injected"):
        TestClient(app, raise_server_exceptions=True, headers={"Authorization": token}).post("/v1/organizations", json=dict(name="Doomed Org"))
    monkeypatch.setattr(onboarding, "OrgMember", real)
    assert organizations() == (0, 0)
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(AccessAudit).where(AccessAudit.action == "org_created")) == audited
    assert register(token, "Retried Org").status_code == 201        # the interrupted attempt does not block a clean retry
    assert organizations() == (1, 1)


# ---------------------------------------------------------------------------------------------- database-authoritative membership
@pytest.fixture
def database_source(monkeypatch):
    monkeypatch.setenv("REGEN_MEMBERSHIP_SOURCE", "database")


def make_org(mint, name):
    subject, token = mint()
    org = register(token, name).json()["id"]
    return subject, org


def member(mint, subject, org, **over):
    return mint(subject=subject, tenant=org, source=over.pop("source", "membership"), **over)[1]


def test_organization_a_cannot_reach_organization_b(mint, database_source):
    sub_a, org_a = make_org(mint, "Org A")
    sub_b, org_b = make_org(mint, "Org B")
    a, b = client(member(mint, sub_a, org_a)), client(member(mint, sub_b, org_b))
    site_a = make_site(a, name="A site", facility_type="custom", timezone="UTC")
    assert [s["id"] for s in a.get("/v1/sites").json()] == [site_a]
    assert b.get("/v1/sites").json() == []
    assert b.get("/v1/sites/%s" % site_a).status_code in (403, 404)
    assert b.post("/v1/work-orders", json=dict(site_id=site_a, title="Intrusion")).status_code in (403, 404)


def test_a_token_claiming_another_organization_is_refused_when_the_database_says_no(mint, database_source):
    sub_a, org_a = make_org(mint, "Org A")
    _, org_b = make_org(mint, "Org B")
    forged = client(member(mint, sub_a, org_b))               # A's account, carrying B's tenant in a correctly signed token
    assert forged.get("/v1/sites").status_code == 403
    assert client(member(mint, sub_a, org_a)).get("/v1/sites").status_code == 200


def test_tenant_claims_the_hook_did_not_write_are_not_accepted(mint, database_source):
    """Metadata alone (no membership marker) is refused, even for a real member of that organization."""
    sub, org = make_org(mint, "Org A")
    assert client(member(mint, sub, org, source=None)).get("/v1/sites").status_code == 401
    assert client(member(mint, sub, org, source="forged")).get("/v1/sites").status_code == 401
    assert client(member(mint, sub, org)).get("/v1/sites").status_code == 200


def test_an_owner_cannot_elevate_to_a_platform_role(mint, database_source):
    sub, org = make_org(mint, "Org A")
    for role in ("platform_admin", "owner", "superuser", "admin "):
        assert client(member(mint, sub, org, role=role)).get("/v1/sites").status_code == 403, role
    # the creator is an organization administrator only: no site is another organization's, and the reserved public tenant stays unreachable
    reserved = client(member(mint, sub, "__public__"))
    assert reserved.get("/v1/sites").status_code == 403
    assert client(member(mint, sub, org)).get("/v1/sites").status_code == 200


def test_a_revoked_member_loses_access_at_once(mint, database_source):
    sub, org = make_org(mint, "Org A")
    token = member(mint, sub, org)
    assert client(token).get("/v1/sites").status_code == 200
    assert onboarding.set_revoked(sub) == 1
    assert client(token).get("/v1/sites").status_code == 403                  # the same, still-valid token
    assert client(token).post("/v1/sites", json=dict(name="After", data_origin="real", config=dict(facility_type="hotel", timezone="UTC", currency="INR", pin="600001"))).status_code == 403
    assert onboarding.set_revoked(sub, revoked=False) == 1
    assert client(token).get("/v1/sites").status_code == 200


def test_a_suspended_organization_stops_all_of_its_members(mint, database_source):
    sub, org = make_org(mint, "Org A")
    token = member(mint, sub, org)
    with Session(engine) as db, db.begin():
        db.get(Organization, org).status = "suspended"
    onboarding.forget_membership_cache()
    assert client(token).get("/v1/sites").status_code == 403


def test_legacy_owner_is_adopted_with_the_same_tenant_and_keeps_access(mint, database_source):
    """The original owner's records live under their old tenant id; adoption gives that tenant a database membership."""
    subject = "owner-" + uuid4().hex[:8]
    tenant = onboarding.adopt_owner(subject, "Original Owner Estates", tenant="owner-legacy-tenant")
    assert tenant == "owner-legacy-tenant"
    assert onboarding.adopt_owner(subject, "Original Owner Estates", tenant=tenant) == tenant      # idempotent
    assert organizations() == (1, 1)
    token = mint(subject=subject, tenant=tenant, source="membership")[1]
    http = client(token)
    site = make_site(http, name="Owner site", facility_type="custom", timezone="UTC")
    assert [s["id"] for s in http.get("/v1/sites").json()] == [site]


def test_public_workflows_stay_anonymous(mint):
    anonymous = client()
    assert anonymous.get("/dashboard/summary").status_code == 200
    assert anonymous.get("/agent-war-room").status_code == 200
    assert anonymous.get("/v1/registration").status_code == 200
    assert anonymous.get("/v1/sites").status_code == 401                         # facility data still needs a member


@pytest.mark.skipif(not POSTGRES, reason="Needs the PostgreSQL integration target.")
def test_postgresql_token_hook_makes_the_database_the_authority():
    """Runs the shipped hook SQL against a stand-in for auth.users, inside the fixture schema."""
    import json
    from pathlib import Path
    from sqlalchemy import text
    with engine.connect() as connection:
        schema = connection.scalar(text("SELECT current_schema()"))
    sql = (Path(__file__).resolve().parents[1] / "scripts" / "supabase_onboarding_hook.sql").read_text(encoding="utf-8")
    fixture_auth = schema + "_auth"
    sql = sql.replace("auth.users", fixture_auth + ".users").replace("public.", schema + ".")
    sql = sql.split("-- The three new tables follow")[0]               # the lockdown half needs Supabase roles
    user_verified, user_unverified, user_member, user_revoked = (str(uuid4()) for _ in range(4))
    with engine.begin() as connection:
        connection.execute(text('CREATE SCHEMA IF NOT EXISTS "%s"' % fixture_auth))
        connection.execute(text('CREATE TABLE "%s".users (id uuid primary key, email_confirmed_at timestamptz)' % fixture_auth))
        connection.execute(text('INSERT INTO "%s".users VALUES (:a, now()), (:b, null), (:c, now()), (:d, now())' % fixture_auth),
                           dict(a=user_verified, b=user_unverified, c=user_member, d=user_revoked))
        connection.exec_driver_sql(sql)
    with Session(engine) as db, db.begin():
        db.add(Organization(id="org-hooktest", name="Hook Test", created_by=user_member))
        db.flush()
        db.add(OrgMember(org_id="org-hooktest", subject=user_member, role="admin", sites="*"))
        db.add(OrgMember(org_id="org-hooktest", subject=user_revoked, role="staff", sites=["s1"], revoked_at=onboarding._now()))

    def run(user, metadata):
        event = {"user_id": user, "claims": {"sub": user, "app_metadata": metadata}}
        with engine.connect() as connection:
            return connection.execute(text('SELECT "%s".regen_access_token_hook(CAST(:e AS jsonb))' % schema), dict(e=json.dumps(event))).scalar()["claims"]["app_metadata"]
    planted = dict(provider="email", tenant_id="victim-tenant", regen_role="admin", regen_sites="*", regen_source="membership")
    member_meta = run(user_member, planted)
    assert (member_meta["tenant_id"], member_meta["regen_role"], member_meta["regen_sites"], member_meta["regen_source"]) == ("org-hooktest", "admin", "*", "membership")
    assert member_meta["regen_email_verified"] is True and member_meta["provider"] == "email"
    for user in (user_verified, user_revoked):                      # planted claims are stripped; no membership, no tenant
        meta = run(user, planted)
        assert not {"tenant_id", "regen_role", "regen_sites", "regen_source"} & set(meta), meta
    assert run(user_verified, {})["regen_email_verified"] is True
    assert run(user_unverified, {})["regen_email_verified"] is False
    assert run(str(uuid4()), {})["regen_email_verified"] is False           # unknown user: not verified, no claims
    with engine.begin() as connection:
        connection.execute(text('DROP SCHEMA "%s" CASCADE' % fixture_auth))
