"""Database outage drill against a running API: telemetry before, during and after a PostgreSQL restart.

    python scripts/chaos_db_outage.py --url http://127.0.0.1:8101 --token-file admin.jwt --stop "<cmd>" --start "<cmd>"

--stop / --start are shell commands that stop and start the database (the drill never touches a database itself).
Reports how long the API took to serve requests again after the database returned, and verifies no batch was lost or duplicated.
"""
import argparse
import subprocess
import time
from datetime import datetime, timedelta, timezone

import httpx


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", required=True)
    ap.add_argument("--token-file", required=True)
    ap.add_argument("--stop", required=True)
    ap.add_argument("--start", required=True)
    ap.add_argument("--retries", type=int, default=3, help="independent retries of the in-flight batch after recovery")
    a = ap.parse_args()
    admin = {"Authorization": "Bearer " + open(a.token_file).read().strip()}
    c = httpx.Client(base_url=a.url, timeout=15, verify=False)
    site = c.post("/v1/sites", headers=admin, json=dict(name="outage drill %d" % time.time(), data_origin="simulated",
                  config=dict(facility_type="hotel", timezone="UTC", currency="INR", pin="600001"))).json()["id"]
    made = c.post("/v1/devices", headers=admin, json=dict(name="drill", site_id=site, simulated=True,
                  metrics=[dict(key="power", quantity="electricity_power", kind="instant")])).json()
    token = c.post("/v1/provision", json=dict(device_id=made["id"], enrollment_code=made["enrollment_code"])).json()["device_token"]
    dev = {"Authorization": "Bearer " + token}

    clock = [datetime.now(timezone.utc).replace(microsecond=0)]

    def batch(batch_id, value):
        clock[0] += timedelta(seconds=1)              # every batch carries its own, unique observation time
        return dict(batch_id=batch_id, sent_at=datetime.now(timezone.utc).isoformat(),
                    observations=[dict(metric="power", observed_at=clock[0].isoformat(), value=value, unit="kW")])

    def send(body):
        start = time.perf_counter()
        try:
            r = c.post("/v1/devices/%s/telemetry" % made["id"], headers=dev, json=body)
            return r.status_code, round((time.perf_counter() - start) * 1000), (r.json().get("replayed") if r.status_code == 200 else None)
        except httpx.HTTPError as error:
            return type(error).__name__, round((time.perf_counter() - start) * 1000), None
    inflight = batch("drill-inflight-0001", 2.0)       # the same content is re-sent until it is acknowledged, as a gateway would
    print("before outage          ", send(batch("drill-before-0001", 1.0)))
    subprocess.run(a.stop, shell=True, check=True, capture_output=True)
    t_down = time.time()
    print("database stopped")
    for i in range(3):
        started = time.perf_counter()
        try:
            ready = c.get("/ready").status_code
        except httpx.HTTPError as error:
            ready = type(error).__name__
        print("during outage: telemetry", send(inflight), "| /ready", ready, "(%d ms total)" % round((time.perf_counter() - started) * 1000))
    subprocess.run(a.start, shell=True, check=True, capture_output=True)
    print("database start requested")
    t0 = time.time()
    failures, first_ok, ack = 0, None, None
    while time.time() - t0 < 90:
        ack = send(inflight)
        if ack[0] == 200:
            first_ok = round(time.time() - t0, 1)
            break
        failures += 1
        time.sleep(0.5)
    print("first success after database returned: %ss, failed attempts before it: %d, ack %s" % (first_ok, failures, ack))
    print("ten further batches:", [send(batch("drill-after-%04d" % i, 3.0 + i))[0] for i in range(10)])
    print("replay of the acknowledged batch ->", send(inflight), "(replayed=True expected)")
    changed = dict(inflight, observations=[dict(inflight["observations"][0], value=99.0)])
    print("different content under a used batch_id ->", send(changed)[0], "(409 expected)")
    end = datetime.now(timezone.utc)
    obs = c.get("/v1/devices/%s/observations" % made["id"], headers=admin, params=dict(metric="power", start=(end - timedelta(hours=1)).isoformat(), end=(end + timedelta(minutes=5)).isoformat(), limit=100)).json()
    values = sorted(o["value"] for o in obs["observations"])
    print("stored observations:", len(values), "values:", values, "(expected 12: 1.0, 2.0 once, 3.0..12.0)")


main()
