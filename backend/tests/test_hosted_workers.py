"""Hosted staging without a background worker (REGEN_WORKERS=manual): work is done at the request, never left in a queue."""
from fastapi.testclient import TestClient

from core import config_check
from main import app
from tests.facility_fixtures import make_site, staff


def test_health_states_whether_workers_run_continuously(monkeypatch):
    client = TestClient(app)
    monkeypatch.delenv("REGEN_WORKERS", raising=False)
    assert client.get("/health").json()["workers"] == "continuous"
    monkeypatch.setenv("REGEN_WORKERS", "manual")
    assert client.get("/health").json()["workers"] == "manual"


def test_a_requested_report_is_built_at_the_request_in_manual_mode(token_for, monkeypatch):
    monkeypatch.setenv("REGEN_WORKERS", "manual")
    client = staff(token_for, "manual-reports")
    site = make_site(client, facility_type="custom", timezone="UTC")
    made = client.post("/v1/sites/%s/report-jobs" % site, json={})
    assert made.status_code == 202 and made.json()["status"] == "done" and made.json()["download"], made.text
    assert client.get(made.json()["download"]).status_code == 200


def test_a_report_still_waits_for_the_worker_in_continuous_mode(token_for, monkeypatch):
    monkeypatch.delenv("REGEN_WORKERS", raising=False)
    client = staff(token_for, "continuous-reports")
    site = make_site(client, facility_type="custom", timezone="UTC")
    assert client.post("/v1/sites/%s/report-jobs" % site, json={}).json()["status"] == "queued"


def test_manual_mode_does_not_skip_the_revocation_check(token_for, monkeypatch):
    monkeypatch.setenv("REGEN_WORKERS", "manual")
    owner, member = staff(token_for, "manual-revoked"), staff(token_for, "manual-revoked", "staff")
    site = make_site(owner, facility_type="custom", timezone="UTC")
    assert owner.post("/v1/access-revocations", json=dict(subject="fixture-user", reason="left")).status_code == 201
    assert member.post("/v1/sites/%s/report-jobs" % site, json={}).status_code == 403


def test_config_check_accepts_only_known_worker_modes():
    base = dict(REGEN_ENV="production", DATABASE_URL="postgresql://x@h/db", REGEN_AUTH_ISSUER="https://i.example", REGEN_AUTH_AUDIENCE="a",
                REGEN_AUTH_CERT_FILE=__file__, ALLOWED_ORIGINS="https://app.example")
    assert not [e for e in config_check.problems(dict(base, REGEN_WORKERS="manual"))[0] if "REGEN_WORKERS" in e]
    assert any("REGEN_WORKERS" in e for e in config_check.problems(dict(base, REGEN_WORKERS="sometimes"))[0])
