import json
import random
import re
import threading
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

from core import hardware
from main import app
from scripts.reference_gateway import Gateway, HttpTransport
from tests.facility_fixtures import calibrate, make_device, make_site, metric, staff

UTC = timezone.utc


class Link:
    """In-process transport with controllable failures. `lose_reply` drops the response after the server has processed it."""

    def __init__(self):
        self.client, self.script, self.calls, self.batch_ids = TestClient(app), [], 0, []

    def post(self, path, payload, headers):
        self.calls += 1
        if "batch_id" in payload:
            self.batch_ids.append(payload["batch_id"])
        step = self.script.pop(0) if self.script else "ok"
        if step == "down":
            raise OSError("network unreachable")
        response = self.client.post(path, json=payload, headers=headers)
        if step == "lose_reply":
            raise OSError("connection reset")
        if isinstance(step, tuple):
            return step[0], {}, step[1]
        return response.status_code, response.json(), dict(response.headers)


def setup(token_for, tenant):
    admin = staff(token_for, tenant)
    site = make_site(admin)
    device, token = make_device(admin, site, [metric("tank", "tank_level_pct", "instant", expected_interval_s=60)])
    calibrate(admin, device)
    return admin, device, token


def readings(count, offset=0, value=50.0):
    start = datetime.now(UTC) - timedelta(hours=22)
    return [dict(metric="tank", observed_at=(start + timedelta(minutes=offset + i)).isoformat(), value=value, unit="%") for i in range(count)]


def stored(admin, device):
    rows, cursor = 0, None
    while True:
        page = admin.get("/v1/devices/%s/observations" % device, params=dict(
            metric="tank", start=(datetime.now(UTC) - timedelta(days=2)).isoformat(), end=datetime.now(UTC).isoformat(), limit=5000, **({"cursor": cursor} if cursor else {}))).json()
        rows += len(page["observations"])
        cursor = page["next_cursor"]
        if not cursor:
            return rows


def test_buffer_survives_outage_and_reboot_then_replays_safely(token_for, tmp_path):
    admin, device, token = setup(token_for, "gw-outage")
    db, sleeps = str(tmp_path / "buffer.db"), []
    offline = Link()
    offline.script = ["down"] * 3
    gateway = Gateway(db, device, token, offline, sleep=sleeps.append, rng=random.Random(1))
    for reading in readings(1200):
        gateway.enqueue(reading)
    assert gateway.flush() == "retry" and gateway.backlog() == 1200
    assert gateway.run_until_delivered(max_rounds=2) == "gave_up" and gateway.backlog() == 1200
    assert sleeps and all(0 < s <= 300 for s in sleeps) and sleeps[1] >= 1
    gateway.db.close()
    online = Link()
    rebooted = Gateway(db, device, token, online, sleep=sleeps.append)
    assert rebooted.backlog() == 1200
    assert rebooted.run_until_delivered() == "delivered" and rebooted.backlog() == 0
    assert set(offline.batch_ids[:3]) == {offline.batch_ids[0]}          # a retry re-sends the identical batch
    assert online.batch_ids[0] == offline.batch_ids[0]                    # and so does the rebooted process
    assert stored(admin, device) == 1200
    assert rebooted.heartbeat() == 200


def test_lost_reply_is_replayed_without_duplicates(token_for, tmp_path):
    admin, device, token = setup(token_for, "gw-lost")
    link = Link()
    link.script = ["lose_reply"]
    gateway = Gateway(str(tmp_path / "b.db"), device, token, link, sleep=lambda s: None)
    for reading in readings(50):
        gateway.enqueue(reading)
    assert gateway.run_until_delivered() == "delivered"
    assert link.batch_ids[0] == link.batch_ids[1] and stored(admin, device) == 50


def test_revoked_credential_pauses_without_losing_backlog(token_for, tmp_path):
    admin, device, token = setup(token_for, "gw-revoked")
    gateway = Gateway(str(tmp_path / "b.db"), device, token, Link(), sleep=lambda s: None)
    for reading in readings(20):
        gateway.enqueue(reading)
    assert admin.post("/v1/devices/%s/revoke" % device, json=dict(reason="fixture")).status_code == 200
    assert gateway.run_until_delivered() == "paused" and gateway.backlog() == 20 and stored(admin, device) == 0


def test_rotated_credential_resumes_delivery(token_for, tmp_path):
    admin, device, token = setup(token_for, "gw-rotate")
    link = Link()
    gateway = Gateway(str(tmp_path / "b.db"), device, token, link, sleep=lambda s: None)
    for reading in readings(20):
        gateway.enqueue(reading)
    new = admin.post("/v1/devices/%s/rotate" % device, json={}).json()["device_token"]
    assert gateway.flush() == "paused" and gateway.backlog() == 20
    gateway.token, gateway.paused = new, False
    assert gateway.run_until_delivered() == "delivered" and stored(admin, device) == 20


def test_rate_limit_retry_after_is_honoured(token_for, tmp_path):
    admin, device, token = setup(token_for, "gw-429")
    link, sleeps = Link(), []
    link.script = [(429, {"Retry-After": "7"})]
    gateway = Gateway(str(tmp_path / "b.db"), device, token, link, sleep=sleeps.append)
    for reading in readings(10):
        gateway.enqueue(reading)
    assert gateway.run_until_delivered() == "delivered" and sleeps == [7.0] and stored(admin, device) == 10


def test_permanent_rejections_go_to_dead_letter_and_do_not_block(token_for, tmp_path):
    admin, device, token = setup(token_for, "gw-dead")
    gateway = Gateway(str(tmp_path / "b.db"), device, token, Link(), sleep=lambda s: None)
    good = readings(5)
    bad = dict(metric="ghost", observed_at=datetime.now(UTC).isoformat(), value=1.0, unit="%")
    malformed = dict(metric="tank", observed_at="not-a-time", value=1.0, unit="%")
    for reading in good[:2] + [bad] + good[2:]:
        gateway.enqueue(reading)
    assert gateway.run_until_delivered() == "delivered"
    assert [why for _, why in gateway.dead_letters()] == ["unknown_metric"] and stored(admin, device) == 5
    gateway.enqueue(malformed)
    gateway.enqueue(readings(1, offset=100)[0])
    assert gateway.dead_letters()[-1][1] == "invalid_observed_at" and gateway.backlog() == 1     # the good one is not poisoned
    assert gateway.run_until_delivered() == "delivered" and stored(admin, device) == 6
    gateway.transport.script = [(422, {})]
    gateway.enqueue(readings(1, offset=101)[0])
    assert gateway.run_until_delivered() == "delivered"
    assert gateway.dead_letters()[-1][1] == "http_422" and gateway.backlog() == 0


@pytest.mark.parametrize("status", [200, 301, 302, 400, 403, 404, 500, 503])
def test_unacknowledged_replies_never_discard_readings(token_for, tmp_path, status):
    """A captive portal, redirect, wrong URL or outage answers something other than an acknowledgement of this batch."""
    admin, device, token = setup(token_for, "gw-keep-%d" % status)
    link, sleeps = Link(), []
    link.script = [(status, {})]
    gateway = Gateway(str(tmp_path / "b.db"), device, token, link, sleep=sleeps.append)
    for reading in readings(5):
        gateway.enqueue(reading)
    assert gateway.flush() == "retry" and gateway.backlog() == 5 and gateway.dead_letters() == [] and gateway.last_status == status
    assert gateway.run_until_delivered() == "delivered" and stored(admin, device) == 5


def test_replaced_buffer_does_not_collide_with_earlier_batches(token_for, tmp_path):
    admin, device, token = setup(token_for, "gw-new-card")
    for name, offset in (("old.db", 0), ("new.db", 500)):
        gateway = Gateway(str(tmp_path / name), device, token, Link(), sleep=lambda s: None)
        for reading in readings(10, offset=offset):
            gateway.enqueue(reading)
        assert gateway.run_until_delivered() == "delivered" and gateway.dead_letters() == []
    assert stored(admin, device) == 20


def test_credential_is_never_sent_in_clear_text_over_a_network():
    for url in ("http://example.com", "ftp://example.com", "example.com"):
        with pytest.raises(ValueError):
            HttpTransport(url)
    HttpTransport("https://example.com"), HttpTransport("http://127.0.0.1:8000"), HttpTransport("http://localhost")


def test_real_http_reply_headers_redirects_and_garbage_are_handled(token_for, tmp_path):
    """Over a real socket: lower-case header names as the API server sends them, a redirect and a non-JSON portal page."""
    admin, device, token = setup(token_for, "gw-socket")
    replies = [(429, [("retry-after", "11")], b"{}"), (302, [("location", "/login")], b""),
               (200, [("content-type", "text/html")], b"<html>Sign in to the network</html>")]
    seen = []

    class Portal(BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(int(self.headers["Content-Length"]))
            seen.append(self.command)
            status, headers, body = replies.pop(0)
            self.send_response(status)
            for name, value in headers:
                self.send_header(name, value)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            seen.append(self.command)
            self.send_response(200)
            self.end_headers()

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Portal)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        gateway = Gateway(str(tmp_path / "b.db"), device, token, HttpTransport("http://127.0.0.1:%d" % server.server_port))
        for reading in readings(3):
            gateway.enqueue(reading)
        assert gateway.flush() == "retry" and gateway.next_delay == 11.0
        assert gateway.flush() == "retry" and gateway.last_status == 302
        assert gateway.flush() == "retry" and gateway.last_status == 200
        assert gateway.backlog() == 3 and gateway.dead_letters() == [] and seen == ["POST"] * 3
    finally:
        server.shutdown()
        server.server_close()


def test_transient_database_conflict_tells_a_device_to_retry(token_for, tmp_path, monkeypatch):
    admin, device, token = setup(token_for, "gw-deadlock")

    class Deadlock(Exception):
        sqlstate = "40P01"

    def boom(*args, **kwargs):
        raise OperationalError("insert", {}, Deadlock())

    gateway = Gateway(str(tmp_path / "b.db"), device, token, Link(), sleep=lambda s: None)
    for reading in readings(5):
        gateway.enqueue(reading)
    with monkeypatch.context() as patched:
        patched.setattr(hardware, "ingest_batch", boom)
        assert gateway.flush() == "retry" and gateway.last_status == 503 and gateway.next_delay == 2.0
    assert gateway.backlog() == 5 and gateway.dead_letters() == []
    assert gateway.run_until_delivered() == "delivered" and stored(admin, device) == 5


def test_documented_contract_examples_match_the_ingestion_api(token_for):
    """The frozen version 1 payloads in the hardware guide are posted to the real API, and its limits compared."""
    guide = (Path(__file__).resolve().parents[2] / "docs" / "FACILITY_AND_HARDWARE_GUIDE.md").read_text(encoding="utf-8")
    section = guide[guide.index("## 4. Hardware contract"):guide.index("## 5. Reference gateway")]
    request, response = [json.loads(block) for block in re.findall(r"```json\n(.*?)```", section, re.S)[:2]]
    admin = staff(token_for, "gw-contract")
    device, token = make_device(admin, make_site(admin), [metric("water_total", "water_volume", "counter", expected_interval_s=60),
                                                          metric("tank", "tank_level_pct", "instant", expected_interval_s=60),
                                                          metric("pump", "equipment_state", "state", expected_interval_s=60)])
    calibrate(admin, device)
    now = datetime.now(UTC) - timedelta(seconds=5)
    request["sent_at"] = now.isoformat()
    for observation in request["observations"]:
        observation["observed_at"] = now.isoformat()
    client, auth = TestClient(app), {"Authorization": "Bearer " + token}
    reply = client.post("/v1/devices/%s/telemetry" % device, json=request, headers=auth)
    assert reply.status_code == 200 and set(reply.json()) == set(response) and reply.json()["accepted"] == len(request["observations"])
    assert [r["status"] for r in reply.json()["results"]] == [r["status"] for r in response["results"]]
    assert client.post("/v1/devices/%s/telemetry" % device, json=request, headers=auth).json()["replayed"] is True
    beat = json.loads(re.search(r"/heartbeat` `(\{.*?\})`", section).group(1))
    assert client.post("/v1/devices/%s/heartbeat" % device, json=dict(beat, sent_at=now.isoformat()), headers=auth).status_code == 200
    assert client.post("/v1/devices/%s/telemetry" % device, json=dict(request, extra=1), headers=auth).status_code == 422
    published = client.get("/v1/interface").json()
    assert published["version"] == "1" and published["max_batch"] == 500
    for name, spec in published["quantities"].items():           # every enforced quantity is documented
        assert "`%s`" % name in section, name
        assert all(unit in section for unit in spec["units"]), name
