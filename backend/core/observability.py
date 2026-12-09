"""Structured logs with secret redaction, request correlation, security headers and Prometheus-style metrics."""
import json
import logging
import os
import re
import threading
import time
import uuid
from collections import defaultdict

REDACTIONS = (
    (re.compile(r"(?i)bearer\s+[A-Za-z0-9._~+/=-]{8,}"), "Bearer [redacted]"),
    (re.compile(r"rgd_[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}"), "rgd_[redacted]"),
    (re.compile(r"eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]*"), "[jwt redacted]"),
    (re.compile(r"(?i)(password|passwd|secret|api[_-]?key|token|dsn|authorization)(\"?\s*[:=]\s*\"?)[^\s\",;&]+"), r"\1\2[redacted]"),
    (re.compile(r"(?i)(postgres(?:ql)?(?:\+\w+)?|mysql|redis)://[^\s@/]+@"), r"\1://[redacted]@"),
    (re.compile(r"(?i)https?://[^\s/@]+:[^\s/@]+@"), "https://[redacted]@"),
)
REQUEST_ID = re.compile(r"^[A-Za-z0-9._-]{8,64}$")


def redact(text):
    text = str(text)
    for pattern, replacement in REDACTIONS:
        text = pattern.sub(replacement, text)
    return text


class JsonFormatter(logging.Formatter):
    def format(self, record):
        entry = dict(ts=time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(record.created)) + "Z", level=record.levelname, logger=record.name,
                     message=redact(record.getMessage()))
        for key in ("request_id", "method", "path", "status", "duration_ms"):
            if hasattr(record, key):
                entry[key] = getattr(record, key)
        if record.exc_info:
            trace = redact(self.formatException(record.exc_info))          # redact first, so a cut cannot expose half a secret
            # the exception itself is at the end of a traceback: keep it when a long one has to be shortened
            entry["exception"] = trace if len(trace) <= 4000 else trace[:1000] + " [...] " + trace[-3000:]
        return json.dumps(entry, ensure_ascii=True)


def configure_logging():
    """JSON logs by default in production; REGEN_LOG_FORMAT=text keeps console output readable elsewhere."""
    fmt = os.getenv("REGEN_LOG_FORMAT") or ("json" if os.getenv("REGEN_ENV") == "production" else "text")
    root = logging.getLogger()
    if fmt == "json" and not any(isinstance(h.formatter, JsonFormatter) for h in root.handlers):
        handler = logging.StreamHandler()
        handler.setFormatter(JsonFormatter())
        root.handlers = [handler]
        root.setLevel(os.getenv("REGEN_LOG_LEVEL", "INFO").upper())
    return fmt


class Streak:
    """Concise logging for a retrying loop: the first failure with its traceback, a one-line reminder at the 2nd, 4th,
    8th ... consecutive failure, and one line when it works again."""

    def __init__(self, log, what):
        self.log, self.what, self.count, self.since = log, what, 0, 0.0

    def failed(self, error):
        self.count += 1
        if self.count == 1:
            self.since = time.monotonic()
            self.log.error("%s failed (%s); retrying from persisted state", self.what, type(error).__name__, exc_info=error)
        elif not self.count & (self.count - 1):
            self.log.warning("%s still failing (%s): %d consecutive failures over %.0f s", self.what, type(error).__name__,
                             self.count, time.monotonic() - self.since)

    def succeeded(self):
        if self.count:
            self.log.warning("%s recovered after %d failed attempt(s) over %.0f s", self.what, self.count, time.monotonic() - self.since)
            self.count = 0


class Metrics:
    def __init__(self):
        self.lock = threading.Lock()
        self.requests = defaultdict(int)
        self.latency_sum = defaultdict(float)
        self.latency_count = defaultdict(int)
        self.started = time.time()

    def observe(self, method, route, status, seconds):
        key = (method, route, "%dxx" % (status // 100))
        with self.lock:
            self.requests[key] += 1
            self.latency_sum[(method, route)] += seconds
            self.latency_count[(method, route)] += 1

    def render(self, gauges=None):
        lines = ["# TYPE regen_http_requests_total counter"]
        with self.lock:
            for (method, route, klass), n in sorted(self.requests.items()):
                lines.append('regen_http_requests_total{method="%s",route="%s",class="%s"} %d' % (method, route, klass, n))
            lines.append("# TYPE regen_http_request_seconds summary")
            for (method, route), total in sorted(self.latency_sum.items()):
                lines.append('regen_http_request_seconds_sum{method="%s",route="%s"} %.6f' % (method, route, total))
                lines.append('regen_http_request_seconds_count{method="%s",route="%s"} %d' % (method, route, self.latency_count[(method, route)]))
        lines.append("# TYPE regen_process_uptime_seconds gauge")
        lines.append("regen_process_uptime_seconds %.0f" % (time.time() - self.started))
        for name, value in sorted((gauges or {}).items()):
            lines.append("# TYPE %s gauge" % name.split("{")[0])
            lines.append("%s %s" % (name, value))
        return "\n".join(lines) + "\n"


metrics = Metrics()


def request_id(header):
    return header if header and REQUEST_ID.match(header) else uuid.uuid4().hex


def security_headers(production):
    headers = {"X-Content-Type-Options": "nosniff", "X-Frame-Options": "DENY", "Referrer-Policy": "no-referrer",
               "Cross-Origin-Resource-Policy": "same-site", "Permissions-Policy": "geolocation=(), camera=(), microphone=()"}
    if production:
        headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    return headers


def operational_gauges():
    """Counts only (no tenant data): monitoring backlog and worker liveness for an operator's scrape."""
    from datetime import datetime, timezone
    from sqlalchemy import func, select
    from sqlalchemy.orm import Session
    from core.database import engine
    from core.hardware import as_utc
    from core.monitoring import MonAlert, MonNotification, MonWorker
    out = {}
    with Session(engine) as db:
        for severity, n in db.execute(select(MonAlert.severity, func.count()).where(MonAlert.status != "resolved").group_by(MonAlert.severity)):
            out['regen_open_alerts{severity="%s"}' % severity] = n
        for status, n in db.execute(select(MonNotification.status, func.count()).where(MonNotification.channel_id != "inapp").group_by(MonNotification.status)):
            out['regen_external_notifications{status="%s"}' % status] = n
        beat = db.scalar(select(func.max(MonWorker.last_beat)))
        out["regen_monitor_worker_heartbeat_age_seconds"] = round((datetime.now(timezone.utc) - as_utc(beat)).total_seconds()) if beat else -1
    return out
