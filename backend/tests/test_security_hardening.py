"""Hardening regressions: pinned webhook delivery over real TLS, SMTP delivery over real STARTTLS, shared rate limits,
site scoping of newer endpoints and background reports. Everything stays on the loopback interface."""
import datetime as dt
import ipaddress
import json
import socketserver
import ssl
import threading
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

import core.monitoring as mon
from core import netguard, ratelimit, reports
from core.database import engine
from main import app, limiter
from tests.facility_fixtures import make_device, make_site, metric, staff
from tests.test_monitoring import hit, reconcile

UTC = timezone.utc


# ------------------------------------------------------------------------------------------ destinations
@pytest.mark.parametrize("address", [
    "127.0.0.1", "10.1.2.3", "172.16.0.1", "192.168.1.1", "169.254.169.254", "100.64.0.1", "0.0.0.0", "224.0.0.1", "255.255.255.255",
    "192.0.2.5", "::1", "::", "fe80::1", "fc00::1", "fec0::1", "ff02::1", "::ffff:127.0.0.1", "::ffff:169.254.169.254",
    "2002:7f00:1::", "2002:a9fe:a9fe::", "64:ff9b::a00:1", "2001:db8::1", "not-an-address"])
def test_restricted_destinations(address):
    assert not netguard.public(address)


@pytest.mark.parametrize("address", ["93.184.216.34", "1.1.1.1", "2606:4700:4700::1111", "::ffff:93.184.216.34"])
def test_public_destinations(address):
    assert netguard.public(address)


def test_one_private_answer_among_public_ones_refuses_the_destination():
    with pytest.raises(netguard.UnsafeDestination):
        netguard.check_outbound_url("https://hooks.example.org/a", lambda h, p: ["93.184.216.34", "10.0.0.5"])


def test_the_validated_address_is_the_one_connected_to_even_if_dns_changes(monkeypatch):
    answers = [["93.184.216.34"], ["127.0.0.1"]]             # a rebinding server: public first, loopback ever after
    monkeypatch.setattr(netguard, "resolve", lambda host, port: answers.pop(0) if len(answers) > 1 else answers[0])
    seen = {}

    class Client:
        def __init__(self, **kw):
            seen["options"] = kw

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def post(self, url, content, headers, extensions):
            seen.update(url=url, host=headers["Host"], sni=extensions["sni_hostname"])
            return type("R", (), {"status_code": 200})()
    monkeypatch.setattr("httpx.Client", Client)
    netguard.post("https://hooks.example.org/a?x=1", b"{}", {})
    assert seen["url"] == "https://93.184.216.34:443/a?x=1" and seen["host"] == seen["sni"] == "hooks.example.org"
    assert seen["options"]["follow_redirects"] is False and seen["options"]["trust_env"] is False
    assert seen["options"]["verify"].check_hostname and seen["options"]["verify"].verify_mode == ssl.CERT_REQUIRED


# ------------------------------------------------------------------------------- real local receivers
def certificate_files(directory):
    """A throwaway CA and a server certificate for hooks.example.test and 127.0.0.1."""
    now = dt.datetime.now(UTC)
    ca_key, key = ec.generate_private_key(ec.SECP256R1()), ec.generate_private_key(ec.SECP256R1())
    ca_name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "RE:GEN test CA")])
    base = lambda subject, public: (x509.CertificateBuilder().subject_name(subject).issuer_name(ca_name).public_key(public)
                                    .serial_number(x509.random_serial_number()).not_valid_before(now - dt.timedelta(minutes=5))
                                    .not_valid_after(now + dt.timedelta(days=1)))
    ca = (base(ca_name, ca_key.public_key()).add_extension(x509.BasicConstraints(ca=True, path_length=None), True)
          .add_extension(x509.KeyUsage(False, False, False, False, False, True, True, False, False), True)
          .add_extension(x509.SubjectKeyIdentifier.from_public_key(ca_key.public_key()), False).sign(ca_key, hashes.SHA256()))
    server = (base(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "hooks.example.test")]), key.public_key())
              .add_extension(x509.SubjectAlternativeName([x509.DNSName("hooks.example.test"), x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]), False)
              .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key()), False)
              .add_extension(x509.ExtendedKeyUsage([x509.ExtendedKeyUsageOID.SERVER_AUTH]), False).sign(ca_key, hashes.SHA256()))
    pem = serialization.Encoding.PEM
    (directory / "ca.pem").write_bytes(ca.public_bytes(pem))
    (directory / "server.pem").write_bytes(server.public_bytes(pem) + key.private_bytes(pem, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    server_context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    server_context.load_cert_chain(directory / "server.pem")
    return server_context, str(directory / "ca.pem")


class Receiver:
    def __init__(self, context):
        self.requests, self.status, self.names = [], [204], []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                body = self.rfile.read(int(self.headers["Content-Length"]))
                outer.requests.append((self.path, dict(self.headers), body))
                code = outer.status.pop(0) if len(outer.status) > 1 else outer.status[0]
                self.send_response(code)
                if code in (301, 302, 307):
                    self.send_header("Location", "https://hooks.example.test/elsewhere")
                self.end_headers()

            def log_message(self, *args):
                pass
        context.sni_callback = lambda sock, name, ctx: outer.names.append(name)
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.socket = context.wrap_socket(self.server.socket, server_side=True)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.port = self.server.server_address[1]

    def close(self):
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture
def receiver(tmp_path, monkeypatch):
    context, ca = certificate_files(tmp_path)
    box = Receiver(context)
    real_public = netguard.public
    # Test-only: treat this one loopback listener as the public receiver. Certificate verification stays fully on.
    monkeypatch.setattr(netguard, "public", lambda a: a == "127.0.0.1" or real_public(a))
    monkeypatch.setattr(netguard, "resolve", lambda host, port: ["127.0.0.1"])
    monkeypatch.setattr(netguard, "PORT", box.port)
    monkeypatch.setattr(netguard, "tls_context", lambda: ssl.create_default_context(cafile=ca))
    monkeypatch.setenv("REGEN_WEBHOOK_SIGNING_KEY", "fixture-master-key")
    yield box
    box.close()


def queued_notification(token_for, tenant, kind="webhook", target="https://hooks.example.test/in"):
    client = staff(token_for, tenant)
    site = make_site(client, facility_type="custom", timezone="UTC")
    made = client.post("/v1/monitoring/channels", json=dict(kind=kind, target=target, label="ops"))
    assert made.status_code == 201, made.text
    now = datetime.now(UTC)
    reconcile(tenant, site, now, hit(severity="critical"))
    return client, site, now


def external(tenant):
    with Session(engine) as db:
        return db.scalars(select(mon.MonNotification).where(mon.MonNotification.tenant == tenant, mon.MonNotification.channel_id != "inapp")).all()


def only_mine(monkeypatch, tenant):
    """Keep deliveries of other tests' leftover notifications out of the way."""
    with Session(engine) as db:
        for note in db.scalars(select(mon.MonNotification).where(mon.MonNotification.tenant != tenant,
                                                                 mon.MonNotification.status.in_(["pending", "failed"]),
                                                                 mon.MonNotification.channel_id != "inapp")):
            note.status = "dead"
        db.commit()


def test_webhook_delivery_over_verified_tls_retries_and_does_not_follow_redirects(token_for, receiver, monkeypatch):
    client, site, now = queued_notification(token_for, "tls-hook")
    only_mine(monkeypatch, "tls-hook")
    receiver.status = [500, 302, 204]
    assert mon.deliver_due(now)["retry"] == 1
    assert mon.deliver_due(now + timedelta(seconds=10))["retry"] == 0                      # still backing off
    assert mon.deliver_due(now + timedelta(seconds=31))["retry"] == 1                      # a redirect is a failure
    assert mon.deliver_due(now + timedelta(seconds=200))["delivered"] == 1
    assert mon.deliver_due(now + timedelta(hours=5)) == dict(delivered=0, retry=0, dead=0)  # never sent again
    assert [r[0] for r in receiver.requests] == ["/in"] * 3                                 # the redirect target was never requested
    path, headers, body = receiver.requests[-1]
    assert headers["Host"] == "hooks.example.test" and receiver.names[-1] == "hooks.example.test"
    assert headers["X-Regen-Signature"].startswith("sha256=")
    assert {json.loads(r[2])["id"] for r in receiver.requests} == {json.loads(body)["id"]}   # stable id lets a receiver de-duplicate


def test_webhook_refuses_an_untrusted_or_wrong_name_certificate(token_for, receiver, monkeypatch):
    client, site, now = queued_notification(token_for, "tls-bad", target="https://other.example.test/in")
    only_mine(monkeypatch, "tls-bad")
    assert mon.deliver_due(now)["retry"] == 1                                               # certificate is not for this name
    assert "CERTIFICATE_VERIFY_FAILED" in external("tls-bad")[0].last_error
    monkeypatch.setattr(netguard, "tls_context", ssl.create_default_context)                # system trust store only
    assert mon.deliver_due(now + timedelta(seconds=31))["retry"] == 1
    assert receiver.requests == []


def test_interrupted_delivery_is_retaken_after_its_lease(token_for, receiver, monkeypatch):
    client, site, now = queued_notification(token_for, "tls-crash")
    only_mine(monkeypatch, "tls-crash")

    class Killed(BaseException):
        pass

    def die(channel, note):
        raise Killed()
    real = mon.TRANSPORTS["webhook"]
    monkeypatch.setitem(mon.TRANSPORTS, "webhook", die)
    with pytest.raises(Killed):
        mon.deliver_due(now)
    monkeypatch.setitem(mon.TRANSPORTS, "webhook", real)
    assert mon.deliver_due(now + timedelta(seconds=60)) == dict(delivered=0, retry=0, dead=0)    # claimed: no double send
    assert mon.deliver_due(now + mon.LEASE + timedelta(seconds=1))["delivered"] == 1
    assert len(receiver.requests) == 1 and external("tls-crash")[0].attempts == 2


class Smtp(socketserver.ThreadingTCPServer):
    daemon_threads = True

    def __init__(self, context):
        self.context, self.messages, self.refuse = context, [], False
        super().__init__(("127.0.0.1", 0), SmtpHandler)
        threading.Thread(target=self.serve_forever, daemon=True).start()


class SmtpHandler(socketserver.BaseRequestHandler):
    def handle(self):
        sock, secure = self.request, False
        stream = sock.makefile("rb")
        say = lambda line: sock.sendall((line + "\r\n").encode())
        say("220 test")
        recipients = []
        while True:
            line = stream.readline().decode("latin-1").strip()
            if not line:
                return
            verb = line.split(" ")[0].upper()
            if verb == "EHLO":
                say("250-test" if not secure else "250 test")
                if not secure:
                    say("250 STARTTLS")
            elif verb == "STARTTLS":
                say("220 go")
                sock = self.server.context.wrap_socket(sock, server_side=True)
                stream, secure = sock.makefile("rb"), True
            elif verb == "RCPT":
                if self.server.refuse:
                    say("450 try later")
                else:
                    recipients.append(line)
                    say("250 ok")
            elif verb == "DATA":
                say("354 send")
                body = []
                while (part := stream.readline()) not in (b".\r\n", b""):
                    body.append(part)
                self.server.messages.append((secure, recipients, b"".join(body).decode()))
                say("250 stored")
            elif verb == "QUIT":
                say("221 bye")
                return
            else:
                say("250 ok")


def test_email_delivery_over_verified_starttls(token_for, tmp_path, monkeypatch):
    context, ca = certificate_files(tmp_path)
    server = Smtp(context)
    try:
        monkeypatch.setenv("REGEN_SMTP_HOST", "127.0.0.1")
        monkeypatch.setenv("REGEN_SMTP_PORT", str(server.server_address[1]))
        monkeypatch.setenv("REGEN_EMAIL_ALLOWED_DOMAINS", "example.org")
        real_context = ssl.create_default_context
        client, site, now = queued_notification(token_for, "smtp", kind="email", target="ops@example.org")
        only_mine(monkeypatch, "smtp")
        assert mon.deliver_due(now)["retry"] == 1                          # the test CA is not trusted: nothing is sent
        assert server.messages == []
        monkeypatch.setattr(mon.ssl, "create_default_context", lambda: real_context(cafile=ca))
        server.refuse = True
        assert mon.deliver_due(now + timedelta(seconds=31))["retry"] == 1
        server.refuse = False
        assert mon.deliver_due(now + timedelta(seconds=200))["delivered"] == 1
        (secure, recipients, body), = server.messages
        assert secure and "ops@example.org" in recipients[0] and "Synthetic detection" in body
    finally:
        server.shutdown()
        server.server_close()


# ------------------------------------------------------------------------------------------ shared limits
def test_allowance_is_shared_between_processes_and_costs_few_queries(monkeypatch):
    claims = []
    real = ratelimit._claim
    monkeypatch.setattr(ratelimit, "_claim", lambda *a: claims.append(a) or real(*a))
    for _ in range(3):
        ratelimit._state.clear()                      # each iteration stands for a different process
        ratelimit.shared_hit("t", "shared", 3)
    ratelimit._state.clear()
    with pytest.raises(Exception) as refused:
        ratelimit.shared_hit("t", "shared", 3)
    assert refused.value.status_code == 429 and int(refused.value.headers["Retry-After"]) >= 1
    claims.clear()
    for _ in range(20):                               # an exhausted key is answered from memory
        with pytest.raises(Exception):
            ratelimit.shared_hit("t", "shared", 3)
    assert claims == []
    for _ in range(200):
        ratelimit.shared_hit("t", "busy", 1000)
    assert len(claims) <= 5                           # leases of 50: 200 requests cost about 4 writes


def test_concurrent_requests_cannot_exceed_the_limit():
    allowed = []

    def attempt():
        try:
            ratelimit.shared_hit("t", "race", 20)
            allowed.append(1)
        except Exception:
            pass
    threads = [threading.Thread(target=attempt) for _ in range(60)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert 1 <= len(allowed) <= 20


def test_limits_still_apply_when_the_shared_store_is_down(monkeypatch):
    def broken(*a):
        raise RuntimeError("store down")
    monkeypatch.setattr(ratelimit, "_claim", broken)
    for _ in range(2):
        ratelimit.shared_hit("t", "offline", 2)
    with pytest.raises(Exception) as refused:
        ratelimit.shared_hit("t", "offline", 2)
    assert refused.value.status_code == 429


def test_users_anonymous_clients_and_expensive_endpoints_have_separate_limits(token_for, monkeypatch):
    site = make_site(staff(token_for, "limits-api"), facility_type="custom", timezone="UTC")
    monkeypatch.setattr(limiter, "enabled", True)
    limiter.reset()
    ratelimit._state.clear()
    monkeypatch.setenv("REGEN_USER_REQUESTS_PER_MIN", "8")
    monkeypatch.setenv("REGEN_EXPENSIVE_PER_MIN", "2")
    monkeypatch.setenv("REGEN_ANON_REQUESTS_PER_MIN", "3")
    try:
        first = TestClient(app, headers={"Authorization": token_for("limits-api", "admin", subject="alice")})
        assert [first.get("/v1/sites/%s/intelligence" % site).status_code for _ in range(3)] == [200, 200, 429]
        codes = [first.get("/v1/sites").status_code for _ in range(7)]
        assert codes.count(200) == 5 and codes[-1] == 429            # 8 per minute including the 3 above
        other = TestClient(app, headers={"Authorization": token_for("limits-api", "admin", subject="bob")})
        assert other.get("/v1/sites").status_code == 200
        anonymous = TestClient(app, client=("203.0.113.50", 5000))
        assert [anonymous.get("/v1/interface").status_code for _ in range(4)][-1] == 429
        assert anonymous.get("/health").status_code == 200
        forged = TestClient(app, client=("203.0.113.50", 5000), headers={"X-Forwarded-For": "198.51.100.9"})
        assert forged.get("/v1/interface").status_code == 429        # an untrusted client cannot pick a new identity
        bad = TestClient(app, client=("203.0.113.60", 5000), headers={"Authorization": "Bearer nonsense"})
        assert [bad.get("/v1/sites").status_code for _ in range(5)][-1] == 429
    finally:
        limiter.reset()
        ratelimit._state.clear()


# ------------------------------------------------------------------------------- scope and background work
def test_scoped_members_see_no_other_site_through_inbox_health_or_projections(token_for):
    client, hidden, now = queued_notification_inapp(token_for, "scope-inbox")
    visible = make_site(client, name="Visible", facility_type="custom", timezone="UTC")
    scoped = TestClient(app, headers={"Authorization": token_for("scope-inbox", "admin", sites=[visible])})
    inbox = scoped.get("/v1/monitoring/notifications").json()
    assert inbox == dict(unread=0, notifications=[])
    note = client.get("/v1/monitoring/notifications").json()
    assert note["unread"] >= 1
    assert scoped.post("/v1/monitoring/notifications/%s/read" % note["notifications"][0]["id"]).status_code == 404
    assert scoped.get("/v1/monitoring/health").json()["external_deliveries"] == {}
    order = client.post("/v1/work-orders", json=dict(site_id=hidden, title="Hidden site job", priority="low")).json()
    projection = dict(site_id=visible, work_order_id=order["id"], category="projected_benefit", resource="water", basis="estimate basis",
                      period_start="2026-01-01", period_end="2026-01-31")
    assert client.post("/v1/outcomes", json=projection).status_code == 404
    assert scoped.post("/v1/maintenance/run").status_code == 403


def queued_notification_inapp(token_for, tenant):
    client = staff(token_for, tenant)
    site = make_site(client, facility_type="custom", timezone="UTC")
    reconcile(tenant, site, datetime.now(UTC), hit(severity="critical"))
    return client, site, None


def test_spreadsheet_formulas_in_configured_units_are_neutralised(token_for):
    client = staff(token_for, "csv")
    site = make_site(client, facility_type="custom", timezone="UTC")
    device, token = make_device(client, site, [metric("odd", "custom", "instant", custom_unit="=1+1", custom_min=0, custom_max=10)])
    now = datetime.now(UTC) - timedelta(minutes=5)
    TestClient(app).post("/v1/devices/%s/telemetry" % device, headers={"Authorization": "Bearer " + token}, json=dict(
        batch_id="csv-batch-0001", sent_at=now.isoformat(), observations=[dict(metric="odd", observed_at=now.isoformat(), value=1, unit="=1+1")]))
    text = client.get("/v1/devices/%s/export.csv" % device, params=dict(metric="odd", start=(now - timedelta(hours=1)).isoformat(),
                                                                      end=(now + timedelta(hours=1)).isoformat())).text
    assert ",'=1+1," in text and ",=1+1," not in text


def test_background_report_lifecycle_scope_and_recovery(token_for):
    client = staff(token_for, "jobs")
    site = make_site(client, facility_type="custom", timezone="UTC")
    made = client.post("/v1/sites/%s/report-jobs" % site, json={})
    assert made.status_code == 202 and made.json()["status"] == "queued"
    job = made.json()["id"]
    assert client.post("/v1/sites/%s/report-jobs" % site, json={}).json()["id"] == job          # no duplicate work
    assert client.get("/v1/report-jobs/%s/result" % job).status_code == 409
    assert staff(token_for, "jobs", "viewer").post("/v1/sites/%s/report-jobs" % site, json={}).status_code == 403
    for stranger in (staff(token_for, "jobs-other"), TestClient(app, headers={"Authorization": token_for("jobs", "admin", sites=["elsewhere"])})):
        assert stranger.get("/v1/report-jobs/%s" % job).status_code == 404
        assert stranger.get("/v1/report-jobs/%s/result" % job).status_code == 404
    with Session(engine) as db:                       # a worker died while building it
        row = db.get(reports.ReportJob, job)
        row.status, row.lease_until, row.attempts = "running", datetime.now(UTC) - timedelta(seconds=1), 1
        db.commit()
    assert reports.process_report_jobs(limit=50)["done"] >= 1
    done = client.get("/v1/report-jobs/%s" % job).json()
    assert done["status"] == "done" and done["progress"] == 100
    download = client.get(done["download"])
    assert download.status_code == 200, download.text
    assert "attachment" in download.headers["content-disposition"]
    assert download.json()["site"]["id"] == site and download.json()["consumption"]["site_totals"] == []
    assert [j["id"] for j in client.get("/v1/sites/%s/report-jobs" % site).json()["jobs"]] == [job]


def test_text_longer_than_its_column_is_refused_not_a_server_error(token_for):
    """PostgreSQL rejects an over-long value at insert time; the request must be turned away first."""
    from tests.facility_fixtures import config
    client = staff(token_for, "sec-lengths")
    site = make_site(client)
    long = "x" * 130
    assert client.post("/v1/sites/%s/zones" % site, json=dict(name="z", kind="k" * 65)).status_code == 422
    assert client.post("/v1/sites/%s/assets" % site, json=dict(name="a", asset_type="t" * 65)).status_code == 422
    assert client.post("/v1/waste-recoveries", json=dict(site_id=site, stream=long, material="m")).status_code == 422
    assert client.post("/v1/waste-recoveries", json=dict(site_id=site, stream="s", material="m", pathway="p" * 41)).status_code == 422
    plan = client.post("/v1/waste-recoveries", json=dict(site_id=site, stream="s" * 120, material="m", pathway="p" * 40)).json()
    assert client.post("/v1/waste-recoveries/%s/verify" % plan["id"], json=dict(receipt_ref=long, actual_kg=1, actual_revenue_minor=1, currency="INR")).status_code == 422
    threshold = dict(id="t" * 65, quantity="tank_level_pct", statistic="latest", comparator="<", value=20)
    answer = client.post("/v1/sites/%s/config" % site, json=dict(expected_version=1, comment="c", config=config(thresholds=[threshold])))
    assert answer.status_code == 422 and "threshold" in answer.text.lower()
    assert client.post("/v1/devices", json=dict(name="d", site_id=site, metrics=[dict(key="k" * 64, quantity="custom", kind="instant", custom_unit="u" * 17,
                                                                                      custom_min=0, custom_max=1)])).status_code == 422


def test_tls_proxy_example_cannot_redirect_the_device_collection():
    """nginx answers `/x` with 301 when a proxied prefix location is `/x/`; the device routes must not be declared that way."""
    import re
    from pathlib import Path
    text = (Path(__file__).resolve().parents[2] / "ops" / "nginx-tls.conf.example").read_text(encoding="utf-8")
    prefixes = re.findall(r"^\s*location\s+(/\S*)\s*\{", text, re.M)
    assert prefixes and not [p for p in prefixes if p != "/" and p.endswith("/")], prefixes
    device = re.search(r"location ~ (\S+) \{", text).group(1)
    assert re.search(device, "/api/v1/devices/abc/telemetry") and re.search(device, "/api/v1/devices/abc/heartbeat")
    assert not re.search(device, "/api/v1/devices") and not re.search(device, "/api/v1/devices/abc/aggregates")


def test_frontend_proxy_resolves_the_api_while_running():
    from pathlib import Path
    # a literal upstream name is resolved once at start-up; after an upgrade recreates the backend that address is stale
    config = (Path(__file__).resolve().parents[2] / "frontend" / "nginx.conf").read_text(encoding="utf-8")
    assert "resolver 127.0.0.11" in config and "proxy_pass $regen_backend;" in config
    assert "proxy_pass http://backend" not in config
