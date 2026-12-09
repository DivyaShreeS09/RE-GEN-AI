"""Synthetic load test for the RE:GEN AI /v1 API. Everything it sends is invented; nothing leaves the target URL.

Registers N virtual (simulated) devices through the real enrollment flow, then runs a mixed workload for a fixed
duration: devices posting telemetry batches concurrently with dashboard users reading the API. Latency percentiles are
measured on the client side per request class; data integrity is checked afterwards by counting stored observations.

    python scripts/loadtest.py --url http://127.0.0.1:8000 --token-file admin.jwt --devices 1000 --users 100 --duration 120

Request limits apply per signed-in identity, so give each virtual user its own: --tokens-file lists one token per line
(distinct subjects of the same tenant, administrator role for registration).
"""
import argparse
import heapq
import json
import random
import statistics
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import httpx

UTC = timezone.utc
METRICS = [
    dict(key="water_total", quantity="water_volume", kind="counter", expected_interval_s=30),
    dict(key="power", quantity="electricity_power", kind="instant", expected_interval_s=30),
    dict(key="tank", quantity="tank_level_pct", kind="instant", expected_interval_s=30),
]


class Stats:
    def __init__(self):
        self.lock = threading.Lock()
        self.samples = {}   # class -> [(seconds, status)]

    def add(self, cls, seconds, status):
        with self.lock:
            self.samples.setdefault(cls, []).append((seconds, status))

    def report(self, wall):
        out = {}
        for cls, rows in sorted(self.samples.items()):
            times = sorted(s for s, _ in rows)
            codes = {}
            for _, code in rows:
                codes[code] = codes.get(code, 0) + 1
            pick = lambda p: round(times[min(len(times) - 1, int(p * len(times)))] * 1000, 1)
            errors = sum(n for c, n in codes.items() if not 200 <= c < 300)
            out[cls] = dict(requests=len(times), rps=round(len(times) / wall, 1), p50_ms=pick(.50), p95_ms=pick(.95), p99_ms=pick(.99),
                            max_ms=round(times[-1] * 1000, 1), mean_ms=round(statistics.mean(times) * 1000, 1), status=codes, error_rate=round(errors / len(times), 4))
        return out


def timed(client, stats, cls, method, path, **kw):
    start = time.perf_counter()
    try:
        response = client.request(method, path, **kw)
        code = response.status_code
    except httpx.HTTPError:
        response, code = None, 599
    stats.add(cls, time.perf_counter() - start, code)
    return response


def post_retrying(client, path, attempts=30, **kw):
    """Registration honours the server's own back-pressure (429 Retry-After) instead of working around it."""
    for _ in range(attempts):
        r = client.post(path, **kw)
        if r.status_code in (200, 201):
            return r
        time.sleep(float(r.headers.get("Retry-After", "0.5")) if r.status_code == 429 else 0.5)
    r.raise_for_status()
    return r


def setup(base, identities, count, workers):
    admin = identities[0]
    with httpx.Client(base_url=base, headers={**admin, **forwarded(200_000)}, timeout=60, verify=False) as c:
        site = c.post("/v1/sites", json=dict(name="Load test campus %d" % int(time.time()), data_origin="simulated",
                      config=dict(facility_type="hotel", timezone="Asia/Kolkata", currency="INR", pin="600001")))
        site.raise_for_status()
        site_id = site.json()["id"]

    def one(i):
        with httpx.Client(base_url=base, headers=forwarded(200_001 + i), timeout=60, verify=False) as c:
            made = post_retrying(c, "/v1/devices", headers=identities[i % len(identities)],
                                 json=dict(name="vdev-%04d" % i, site_id=site_id, metrics=METRICS, simulated=True)).json()
            p = post_retrying(c, "/v1/provision", json=dict(device_id=made["id"], enrollment_code=made["enrollment_code"]))
            return made["id"], p.json()["device_token"]

    with ThreadPoolExecutor(workers) as pool:
        devices = list(pool.map(one, range(count)))
    return site_id, devices


def forwarded(n):
    """Distinct client address per virtual client, as a reverse proxy would set it (CGNAT range, never a trusted proxy)."""
    if not ARGS.forwarded:
        return {}
    return {"X-Forwarded-For": "100.64.%d.%d" % ((n // 250) % 250, n % 250 + 1), "X-Forwarded-Proto": "https"}


def run(args):
    path = args.tokens_file or args.token_file
    identities = [{"Authorization": "Bearer " + line.strip()} for line in open(path).read().splitlines() if line.strip()]
    admin = identities[0]
    t0 = time.perf_counter()
    site_id, devices = setup(args.url, identities, args.devices, 32)
    setup_s = time.perf_counter() - t0
    print("registered %d devices in %.1f s" % (len(devices), setup_s), flush=True)

    stats, stop, sent = Stats(), threading.Event(), {}
    sent_lock = threading.Lock()
    counters = {d: 0.0 for d, _ in devices}
    seq = {d: 0 for d, _ in devices}

    due = []                      # heap of (due_time, index) so a small worker pool drives every virtual device
    due_lock = threading.Lock()
    rnd_all = random.Random(5)
    start_at = time.perf_counter()
    for index in range(len(devices)):
        heapq.heappush(due, (start_at + rnd_all.random() * args.interval, index))

    def device_worker(worker_id):
        rnd = random.Random(worker_id)
        with httpx.Client(base_url=args.url, timeout=30, verify=False) as c:
            while not stop.is_set():
                with due_lock:
                    item = heapq.heappop(due) if due and due[0][0] <= time.perf_counter() else None
                if item is None:
                    stop.wait(0.01)
                    continue
                index = item[1]
                device_id, token = devices[index]
                now = datetime.now(UTC)
                observations = []
                for k in range(args.points):
                    at = (now - timedelta(seconds=(args.points - 1 - k) * 5)).replace(microsecond=0)
                    counters[device_id] += rnd.uniform(0, 3)
                    observations += [dict(metric="water_total", observed_at=at.isoformat(), value=round(counters[device_id], 3), unit="L"),
                                     dict(metric="power", observed_at=at.isoformat(), value=round(rnd.uniform(0.4, 3.0), 3), unit="kW"),
                                     dict(metric="tank", observed_at=at.isoformat(), value=round(rnd.uniform(30, 90), 2), unit="%")]
                seq[device_id] += 1
                body = dict(batch_id="lt-%s-%d" % (device_id[:8], seq[device_id]), sent_at=now.isoformat(), observations=observations)
                r = timed(c, stats, "telemetry_ingest", "POST", "/v1/devices/%s/telemetry" % device_id, json=body,
                          headers={"Authorization": "Bearer " + token, **forwarded(index)})
                if r is not None and r.status_code == 200:
                    accepted = r.json().get("accepted", 0)
                    with sent_lock:
                        sent[device_id] = sent.get(device_id, 0) + accepted
                with due_lock:
                    heapq.heappush(due, (time.perf_counter() + args.interval * rnd.uniform(0.9, 1.1), index))

    def user_loop(index):
        rnd = random.Random(10_000 + index)
        with httpx.Client(base_url=args.url, headers={**identities[index % len(identities)], **forwarded(100_000 + index)}, timeout=30, verify=False) as c:
            time.sleep(rnd.random() * 2)
            while not stop.is_set():
                device_id = rnd.choice(devices)[0]
                end = datetime.now(UTC)
                choice = rnd.random()
                if choice < .18:
                    timed(c, stats, "list_sites", "GET", "/v1/sites")
                elif choice < .36:
                    timed(c, stats, "site_intelligence", "GET", "/v1/sites/%s/intelligence" % site_id)
                elif choice < .52:
                    timed(c, stats, "alerts", "GET", "/v1/monitoring/alerts", params=dict(site_id=site_id, limit=50))
                elif choice < .68:
                    timed(c, stats, "devices_list", "GET", "/v1/devices", params=dict(site_id=site_id, limit=50))
                elif choice < .84:
                    timed(c, stats, "history_hourly", "GET", "/v1/devices/%s/aggregates" % device_id,
                          params=dict(metric="power", resolution="hour", start=(end - timedelta(hours=24)).isoformat(), end=end.isoformat()))
                elif choice < .94:
                    timed(c, stats, "device_health", "GET", "/v1/devices/%s/health" % device_id)
                else:
                    timed(c, stats, "monitoring_health", "GET", "/v1/monitoring/health")
                stop.wait(rnd.uniform(0.5, 1.5) * args.think)

    threads = [threading.Thread(target=device_worker, args=(i,), daemon=True) for i in range(args.device_workers)]
    threads += [threading.Thread(target=user_loop, args=(i,), daemon=True) for i in range(args.users)]
    start = time.perf_counter()
    for t in threads:
        t.start()
    time.sleep(args.duration)
    stop.set()
    for t in threads:
        t.join(timeout=60)
    wall = time.perf_counter() - start

    # Integrity: every accepted observation must be stored exactly once (checked on a sample of devices, after the load stops).
    stored_total, mismatched, unreadable = 0, 0, 0
    try:
        with httpx.Client(base_url=args.url, headers={**admin, **forwarded(300_000)}, timeout=120, verify=False) as c:
            for device_id, _ in random.Random(1).sample(devices, min(len(devices), args.verify)):
                end = datetime.now(UTC) + timedelta(minutes=5)
                r = c.get("/v1/devices/%s/observations" % device_id, params=dict(metric="water_total", start=(end - timedelta(hours=2)).isoformat(), end=end.isoformat(), limit=5000))
                if r.status_code != 200:
                    unreadable += 1
                    continue
                rows = r.json().get("observations", [])
                stored_total += len(rows)
                if len(rows) * 3 != sent.get(device_id, 0):
                    mismatched += 1
    except httpx.HTTPError as error:
        unreadable += 1
        print("integrity check interrupted:", type(error).__name__)
    result = dict(workload=dict(identities=len(identities), devices=len(devices), dashboard_users=args.users, duration_s=round(wall, 1), device_interval_s=args.interval,
                                points_per_batch=args.points, observations_per_batch=args.points * 3, setup_s=round(setup_s, 1)),
                  accepted_observations_total=sum(sent.values()), integrity=dict(devices_checked=min(len(devices), args.verify), stored_in_sample=stored_total,
                                                                                  devices_with_count_mismatch=mismatched, unreadable=unreadable),
                  classes=stats.report(wall))
    print(json.dumps(result, indent=2))
    if args.out:
        open(args.out, "w").write(json.dumps(result, indent=2))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", required=True)
    ap.add_argument("--token-file")
    ap.add_argument("--tokens-file", help="one token per line; virtual users rotate through them")
    ap.add_argument("--devices", type=int, default=1000)
    ap.add_argument("--users", type=int, default=100)
    ap.add_argument("--duration", type=int, default=120)
    ap.add_argument("--interval", type=float, default=30, help="seconds between a device's batches")
    ap.add_argument("--points", type=int, default=4, help="timestamps per batch (3 metrics each)")
    ap.add_argument("--think", type=float, default=2.0, help="mean dashboard user think time (s)")
    ap.add_argument("--verify", type=int, default=50)
    ap.add_argument("--device-workers", type=int, default=48, help="threads multiplexing all virtual devices")
    ap.add_argument("--out")
    ap.add_argument("--forwarded", action="store_true", help="send a distinct X-Forwarded-For per virtual client (the proxy topology)")
    ARGS = ap.parse_args()
    if not (ARGS.token_file or ARGS.tokens_file):
        ap.error("--token-file or --tokens-file is required")
    run(ARGS)
