"""Reference edge gateway for the RE:GEN AI /v1 telemetry interface (Python standard library only).

Readings are written to a durable SQLite queue before any network use. A batch is frozen (same id, same
content) at first attempt, so a retry after any failure is idempotent on the server. A reading leaves the queue
only when the server acknowledges the batch, or when it can never succeed (it is malformed, or the server answered
409/413/422): those go to a dead-letter table for staff review. Every other outcome (network, redirect, captive
portal, 400/403/404, 429, 5xx) keeps the data and backs off; a rejected credential pauses delivery. HTTPS is
required except to this machine, certificates are verified and redirects are never followed. Failures, recovery and
set-aside readings are logged (logger regen.gateway) without the credential or any reading value.

    python scripts/reference_gateway.py --db buffer.db --url https://host --device ID --token-file token.txt \
        --read-jsonl readings.jsonl
Each JSONL line: {"metric": "...", "observed_at": "<ISO-8601 with offset>", "value": 1.0, "unit": "L"}.
"""
import argparse
import http.client
import json
import logging
import math
import random
import re
import secrets
import sqlite3
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from datetime import datetime, timezone

log = logging.getLogger("regen.gateway")
BATCH_SIZE = 500
NEVER_ACCEPTABLE = (409, 413, 422)       # this exact batch cannot succeed; every other failure keeps the data
FIELDS = {"metric", "observed_at", "value", "unit", "seq"}


def invalid(reading):
    """Why the server could never accept this reading, or None. One bad reading must not condemn its whole batch."""
    if not isinstance(reading, dict) or set(reading) - FIELDS:
        return "invalid_fields"
    metric, unit, value, at, seq = (reading.get(name) for name in ("metric", "unit", "value", "observed_at", "seq"))
    if not isinstance(metric, str) or not re.fullmatch(r"[a-z0-9][a-z0-9_.-]{0,63}", metric):
        return "invalid_metric"
    if not isinstance(unit, str) or not 1 <= len(unit) <= 16:
        return "invalid_unit"
    if not isinstance(value, (bool, int, float)) or not math.isfinite(value):
        return "invalid_value"
    if seq is not None and (not isinstance(seq, int) or not 0 <= seq <= 2 ** 62):
        return "invalid_seq"
    try:
        if datetime.fromisoformat(at.replace("Z", "+00:00")).utcoffset() is None:
            return "invalid_observed_at"
    except (AttributeError, ValueError):
        return "invalid_observed_at"
    return None


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None                      # a followed POST would lose its body; report the 3xx instead


class HttpTransport:
    """POST JSON, return (status, body, headers). Network failures raise OSError."""

    def __init__(self, base_url, timeout=15):
        parts = urllib.parse.urlsplit(base_url)
        if parts.scheme != "https" and not (parts.scheme == "http" and parts.hostname in ("127.0.0.1", "localhost", "::1")):
            raise ValueError("Use https: the device credential must not cross a network in clear text.")
        self.base_url, self.timeout = base_url.rstrip("/"), timeout
        self.opener = urllib.request.build_opener(_NoRedirect)

    def post(self, path, payload, headers):
        request = urllib.request.Request(self.base_url + path, json.dumps(payload).encode(), method="POST",
                                         headers={"Content-Type": "application/json", **headers})
        try:
            with self.opener.open(request, timeout=self.timeout) as response:
                return response.status, self._body(response), dict(response.headers)
        except urllib.error.HTTPError as error:
            return error.code, self._body(error), dict(error.headers)
        except urllib.error.URLError as error:
            raise OSError(str(error.reason))
        except http.client.HTTPException as error:      # a truncated or garbled reply is a network failure
            raise OSError(str(error))

    @staticmethod
    def _body(response):
        try:
            body = json.loads(response.read() or b"{}")
        except ValueError:
            return {}
        return body if isinstance(body, dict) else {}


class Gateway:
    def __init__(self, db_path, device_id, token, transport, clock=time.time, sleep=time.sleep, rng=None):
        self.device_id, self.token, self.transport = device_id, token, transport
        self.clock, self.sleep, self.rng = clock, sleep, rng or random.Random()
        self.db = sqlite3.connect(db_path)
        self.db.executescript("""
            PRAGMA journal_mode=WAL; PRAGMA synchronous=FULL;
            CREATE TABLE IF NOT EXISTS queue (id INTEGER PRIMARY KEY AUTOINCREMENT, reading TEXT NOT NULL, batch TEXT);
            CREATE TABLE IF NOT EXISTS batches (id TEXT PRIMARY KEY, sent_at TEXT NOT NULL, attempts INTEGER NOT NULL DEFAULT 0);
            CREATE TABLE IF NOT EXISTS dead_letter (id INTEGER PRIMARY KEY AUTOINCREMENT, reading TEXT NOT NULL, reason TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS state (key TEXT PRIMARY KEY, value TEXT NOT NULL);""")
        # Batch ids carry an identifier of this buffer, so a replaced or wiped buffer cannot collide with earlier batches.
        with self.db:
            self.db.execute("INSERT OR IGNORE INTO state (key, value) VALUES ('buffer_id', ?)", (secrets.token_hex(6),))
        self.buffer_id = self.db.execute("SELECT value FROM state WHERE key='buffer_id'").fetchone()[0]
        self.failures, self.paused, self.last_status, self.next_delay = 0, False, None, 0.0
        self.reason = None

    # ----------------------------------------------------------------------- buffering
    def enqueue(self, reading):
        """Queue one reading durably. A reading the server could never accept goes straight to the dead-letter table."""
        why = invalid(reading)
        with self.db:
            if why:
                self.db.execute("INSERT INTO dead_letter (reading, reason) VALUES (?, ?)", (json.dumps(reading, default=str), why))
            else:
                self.db.execute("INSERT INTO queue (reading) VALUES (?)", (json.dumps(reading, sort_keys=True),))
        return why is None

    def backlog(self):
        return self.db.execute("SELECT count(*) FROM queue").fetchone()[0]

    def dead_letters(self):
        return [(json.loads(r), why) for r, why in self.db.execute("SELECT reading, reason FROM dead_letter ORDER BY id")]

    def _freeze(self):
        """Return the oldest unsent batch, creating and persisting it first if necessary."""
        row = self.db.execute("SELECT batch FROM queue WHERE batch IS NOT NULL ORDER BY id LIMIT 1").fetchone()
        if row is None:
            ids = [r[0] for r in self.db.execute("SELECT id FROM queue ORDER BY id LIMIT ?", (BATCH_SIZE,))]
            if not ids:
                return None
            batch_id = "gw-%s-%s-%d-%d" % (self.device_id[:8], self.buffer_id, ids[0], ids[-1])
            with self.db:
                self.db.execute("INSERT OR IGNORE INTO batches (id, sent_at) VALUES (?, ?)", (batch_id, self._now()))
                self.db.executemany("UPDATE queue SET batch=? WHERE id=?", [(batch_id, i) for i in ids])
        else:
            batch_id = row[0]
        return batch_id

    def _now(self):
        return datetime.fromtimestamp(self.clock(), timezone.utc).isoformat()

    # ------------------------------------------------------------------------- delivery
    def flush(self):
        """Deliver every frozen/queued batch once. Returns 'ok', 'retry', 'paused' or 'empty'."""
        outcome = "empty"
        while True:
            batch_id = self._freeze()
            if batch_id is None:
                return outcome
            rows = self.db.execute("SELECT id, reading FROM queue WHERE batch=? ORDER BY id", (batch_id,)).fetchall()
            readings = [json.loads(r) for _, r in rows]
            with self.db:
                self.db.execute("UPDATE batches SET attempts=attempts+1, sent_at=? WHERE id=?", (self._now(), batch_id))
            try:
                status, body, headers = self.transport.post("/v1/devices/%s/telemetry" % self.device_id, dict(
                    batch_id=batch_id, sent_at=self._now(), observations=readings), {"Authorization": "Bearer " + self.token})
            except OSError as error:
                self.last_status = None
                return self._failed(None, "network: %s" % str(error)[:160])
            self.last_status = status
            if status == 200 and body.get("batch_id") == batch_id and len(body.get("results") or []) == len(rows):
                self._settle(rows, readings, body, batch_id)
                if self.failures:
                    log.warning("delivery recovered after %d failed attempt(s); backlog %d", self.failures, self.backlog())
                self.failures, self.reason, outcome = 0, None, "ok"
            elif status == 401:
                if not self.paused:
                    log.error("credential rejected (HTTP 401): delivery paused, %d reading(s) kept", self.backlog())
                self.paused = True
                return "paused"            # credential revoked or rotated: keep the backlog for staff
            elif status in NEVER_ACCEPTABLE:
                self._quarantine(rows, batch_id, "http_%d" % status)
                log.error("batch refused (HTTP %d): %d reading(s) moved to dead_letter for review", status, len(rows))
                outcome = "ok"
            else:                           # anything else, including a 200 that does not acknowledge this batch
                waits = status in (429, 503)
                after = next((v for k, v in headers.items() if k.lower() == "retry-after"), None) if waits else None
                return self._failed(after, "HTTP %d%s" % (status, " without acknowledgement" if status == 200 else ""))

    def _settle(self, rows, readings, body, batch_id):
        verdicts = {r["index"]: r for r in body.get("results", [])}
        refused = Counter()
        with self.db:
            for index, (queue_id, raw) in enumerate(rows):
                verdict = verdicts.get(index, {})
                if verdict.get("status") in ("conflict", "rejected"):
                    refused[str(verdict.get("reason") or verdict["status"])[:40]] += 1
                    self.db.execute("INSERT INTO dead_letter (reading, reason) VALUES (?, ?)", (raw, verdict.get("reason") or verdict["status"]))
                self.db.execute("DELETE FROM queue WHERE id=?", (queue_id,))
            self.db.execute("DELETE FROM batches WHERE id=?", (batch_id,))
        if refused:
            log.warning("%d reading(s) not accepted, moved to dead_letter: %s", sum(refused.values()), dict(refused))

    def _quarantine(self, rows, batch_id, reason):
        with self.db:
            self.db.executemany("INSERT INTO dead_letter (reading, reason) VALUES (?, ?)", [(r, reason) for _, r in rows])
            self.db.execute("DELETE FROM queue WHERE batch=?", (batch_id,))
            self.db.execute("DELETE FROM batches WHERE id=?", (batch_id,))

    def _failed(self, retry_after, why):
        self.failures += 1
        try:
            self.next_delay = min(3600.0, max(0.0, float(retry_after)))
        except (TypeError, ValueError):
            self.next_delay = min(300.0, 2.0 ** min(self.failures, 9)) * (0.5 + self.rng.random() / 2)
        # A long outage must stay readable: report a new cause at once, then the 1st, 2nd, 4th, 8th ... failure.
        if why != self.reason or not self.failures & (self.failures - 1):
            log.warning("delivery failed (%s): attempt %d, backlog %d, next try in %.0f s", why, self.failures, self.backlog(), self.next_delay)
        self.reason = why
        return "retry"

    def run_until_delivered(self, max_rounds=1000):
        """Flush with backoff until the backlog is empty or the credential is rejected."""
        for _ in range(max_rounds):
            result = self.flush()
            if result in ("empty", "ok") and self.backlog() == 0:
                return "delivered"
            if result == "paused":
                return "paused"
            if result == "retry":
                self.sleep(self.next_delay)
        return "gave_up"

    def heartbeat(self):
        try:
            return self.transport.post("/v1/devices/%s/heartbeat" % self.device_id, dict(
                sent_at=self._now(), backlog=self.backlog(), firmware="reference-gateway-1"), {"Authorization": "Bearer " + self.token})[0]
        except OSError:
            return None


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--db", required=True)
    parser.add_argument("--url", required=True)
    parser.add_argument("--device", required=True)
    parser.add_argument("--token-file", required=True, help="File holding the device credential; never pass it on the command line.")
    parser.add_argument("--read-jsonl", required=True)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    with open(args.token_file, encoding="utf-8") as handle:
        token = handle.read().strip()
    gateway = Gateway(args.db, args.device, token, HttpTransport(args.url))
    with open(args.read_jsonl, encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                gateway.enqueue(json.loads(line))
    gateway.heartbeat()
    print(gateway.run_until_delivered(), "backlog:", gateway.backlog(), "dead letters:", len(gateway.dead_letters()))


if __name__ == "__main__":
    main()
