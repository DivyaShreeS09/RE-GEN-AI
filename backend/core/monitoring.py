"""Continuous monitoring: persistent alerts, notification delivery and an idempotent, restart-safe evaluation cycle.

Evaluation is deterministic and never calls a language model, so monitoring keeps working when every AI provider is down.
One alert row exists per (tenant, site, dedup key); repeat detections raise its occurrence count instead of creating
duplicates. An alert clears only after several consecutive clean evaluations (hysteresis) and a resolved alert stays
quiet for a cooldown period. Unacknowledged alerts escalate. Notifications are persisted before delivery, retried with
backoff, and an in-app inbox never depends on an external service.
"""
import hashlib
import hmac
import json
import logging
import time
from collections import Counter, defaultdict
import os
import smtplib
import ssl
import uuid
from datetime import timedelta
from email.message import EmailMessage
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import Field
from sqlalchemy import (JSON, Boolean, CheckConstraint, Column, DateTime, Index, Integer, String, Text, UniqueConstraint, func, select,
                        update)
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from core.auth import Member, require_member
from core.database import Base, engine, log_access
from core.facility import Site, current_config, owned_site, _fk
from core.hardware import HwDevice, as_utc, device_health, evaluate_site, run_maintenance, utc_now
from core.intelligence import energy_intelligence, water_intelligence
from core import netguard
from core.netguard import UnsafeDestination, check_outbound_url
from core.ratelimit import purge_stale
from core.recovery import Input, Name, admin

router = APIRouter(prefix="/v1/monitoring", tags=["Monitoring"])
log = logging.getLogger("regen.monitoring")
SEVERITIES = ("info", "warning", "critical")
RANK = {s: i for i, s in enumerate(SEVERITIES)}
MAX_ATTEMPTS = 5
MAX_ESCALATION = 2
LEASE = timedelta(minutes=5)


def new_id():
    return uuid.uuid4().hex


# ------------------------------------------------------------------------------------------------ models
class MonSchedule(Base):
    """Per-site monitoring configuration and next due time."""
    __tablename__ = "mon_schedules"
    __table_args__ = (UniqueConstraint("tenant", "site_id"), _fk("site_id", target="facility_sites"), UniqueConstraint("tenant", "id"),
                      CheckConstraint("interval_s >= 60", name="ck_mon_interval"), Index("ix_mon_schedule_due", "enabled", "next_run_at"))
    id = Column(String(32), primary_key=True)
    tenant = Column(String(128), nullable=False)
    site_id = Column(String(32), nullable=False)
    enabled = Column(Boolean, nullable=False, default=True)
    interval_s = Column(Integer, nullable=False, default=300)
    clear_after = Column(Integer, nullable=False, default=3)
    cooldown_s = Column(Integer, nullable=False, default=1800)
    escalate_critical_s = Column(Integer, nullable=False, default=900)
    escalate_warning_s = Column(Integer, nullable=False, default=14400)
    next_run_at = Column(DateTime(timezone=True), nullable=False, default=utc_now)
    last_run_at = Column(DateTime(timezone=True))
    last_status = Column(String(16))
    last_error = Column(String(200))


class MonRun(Base):
    """One row per (site, interval window): the unique key makes a scheduled job idempotent across workers and restarts."""
    __tablename__ = "mon_runs"
    __table_args__ = (_fk("site_id", target="facility_sites"),)
    site_id = Column(String(32), primary_key=True)
    window = Column(String(32), primary_key=True)
    tenant = Column(String(128), nullable=False, index=True)
    status = Column(String(12), nullable=False)
    worker = Column(String(64))
    lease_until = Column(DateTime(timezone=True))
    started_at = Column(DateTime(timezone=True), nullable=False, default=utc_now)
    finished_at = Column(DateTime(timezone=True))
    summary = Column(JSON)


class MonAlert(Base):
    __tablename__ = "mon_alerts"
    __table_args__ = (UniqueConstraint("tenant", "site_id", "dedup_key"), UniqueConstraint("tenant", "id"), _fk("site_id", target="facility_sites"),
                      CheckConstraint("status in ('open','acknowledged','resolved')", name="ck_mon_alert_status"),
                      CheckConstraint("severity in ('info','warning','critical')", name="ck_mon_alert_severity"),
                      Index("ix_mon_alert_list", "tenant", "site_id", "status", "last_seen"))
    id = Column(String(32), primary_key=True)
    tenant = Column(String(128), nullable=False)
    site_id = Column(String(32), nullable=False)
    dedup_key = Column(String(200), nullable=False)
    source = Column(String(16), nullable=False)
    type = Column(String(64), nullable=False)
    severity = Column(String(8), nullable=False)
    status = Column(String(12), nullable=False, default="open")
    title = Column(String(200), nullable=False)
    evidence = Column(JSON, nullable=False)
    device_id = Column(String(32))
    asset_id = Column(String(32))
    zone_id = Column(String(32))
    data_origin = Column(String(10), nullable=False)
    first_seen = Column(DateTime(timezone=True), nullable=False)
    last_seen = Column(DateTime(timezone=True), nullable=False)
    occurrences = Column(Integer, nullable=False, default=1)
    reopened = Column(Integer, nullable=False, default=0)
    suppressed = Column(Integer, nullable=False, default=0)
    clear_streak = Column(Integer, nullable=False, default=0)
    cooldown_until = Column(DateTime(timezone=True))
    assigned_to = Column(String(128))
    acknowledged_by = Column(String(128))
    acknowledged_at = Column(DateTime(timezone=True))
    resolved_by = Column(String(128))
    resolved_at = Column(DateTime(timezone=True))
    resolution_note = Column(Text)
    escalation_level = Column(Integer, nullable=False, default=0)
    escalated_at = Column(DateTime(timezone=True))
    work_order_id = Column(String(32))


class MonAlertEvent(Base):
    __tablename__ = "mon_alert_events"
    __table_args__ = (_fk("alert_id", target="mon_alerts"), Index("ix_mon_event_alert", "alert_id", "at"))
    id = Column(String(32), primary_key=True)
    tenant = Column(String(128), nullable=False)
    alert_id = Column(String(32), nullable=False)
    at = Column(DateTime(timezone=True), nullable=False, default=utc_now)
    actor = Column(String(128), nullable=False)
    action = Column(String(24), nullable=False)
    detail = Column(JSON)


class MonChannel(Base):
    __tablename__ = "mon_channels"
    __table_args__ = (UniqueConstraint("tenant", "id"), CheckConstraint("kind in ('webhook','email')", name="ck_mon_channel_kind"))
    id = Column(String(32), primary_key=True)
    tenant = Column(String(128), nullable=False, index=True)
    kind = Column(String(8), nullable=False)
    target = Column(String(500), nullable=False)
    label = Column(String(160), nullable=False)
    min_severity = Column(String(8), nullable=False, default="warning")
    site_id = Column(String(32))
    enabled = Column(Boolean, nullable=False, default=True)
    created_by = Column(String(128), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utc_now)


class MonNotification(Base):
    __tablename__ = "mon_notifications"
    __table_args__ = (UniqueConstraint("alert_id", "channel_id", "seq"), _fk("alert_id", target="mon_alerts"),
                      CheckConstraint("status in ('pending','delivered','failed','dead')", name="ck_mon_note_status"),
                      Index("ix_mon_note_due", "status", "next_attempt_at"), Index("ix_mon_note_inbox", "tenant", "channel_id", "created_at"))
    id = Column(String(32), primary_key=True)
    tenant = Column(String(128), nullable=False)
    alert_id = Column(String(32), nullable=False)
    channel_id = Column(String(32), nullable=False)       # 'inapp' or a MonChannel id
    seq = Column(Integer, nullable=False)                 # alert notification sequence: makes creation idempotent
    kind = Column(String(24), nullable=False)             # opened, escalated, severity_raised, assigned, resolved
    severity = Column(String(8), nullable=False)
    title = Column(String(200), nullable=False)
    payload = Column(JSON, nullable=False)
    status = Column(String(10), nullable=False, default="pending")
    attempts = Column(Integer, nullable=False, default=0)
    next_attempt_at = Column(DateTime(timezone=True), nullable=False, default=utc_now)
    last_error = Column(String(200))
    created_at = Column(DateTime(timezone=True), nullable=False, default=utc_now)
    delivered_at = Column(DateTime(timezone=True))
    read_at = Column(DateTime(timezone=True))


class MonWorker(Base):
    """Worker liveness. Holds no tenant data."""
    __tablename__ = "mon_workers"
    id = Column(String(64), primary_key=True)
    started_at = Column(DateTime(timezone=True), nullable=False)
    last_beat = Column(DateTime(timezone=True), nullable=False)
    last_cycle = Column(JSON)
    cycles = Column(Integer, nullable=False, default=0)


# ------------------------------------------------------------------------------------------ detection
RESTATES = dict(tank_low_level=("<", "<="), tank_overflow_risk=(">", ">="))      # built-in signal -> same-direction limits


def candidates(db, site, config, now):
    """Deterministic detections for one site as dedup-keyed dicts, and the set of sources that evaluated successfully."""
    found, evaluated = {}, set()
    for device in db.scalars(select(HwDevice).where(HwDevice.site_id == site.id, HwDevice.tenant == site.tenant, HwDevice.status == "active")):
        status = device_health(db, device, now)["status"]
        if status in ("stale", "offline"):
            found["device_%s:%s" % (status, device.id)] = dict(
                source="health", type="device_" + status, severity="critical" if status == "offline" else "warning", device_id=device.id,
                title="Device %s: %s" % (status, device.name), data_origin="simulated" if device.simulated else "real",
                asset_id=device.asset_id, zone_id=device.zone_id,
                evidence=dict(device_id=device.id, status=status, last_seen=as_utc(device.last_seen).isoformat() if device.last_seen else None,
                              heartbeat_interval_s=device.heartbeat_interval_s))
        # a stale/offline state supersedes older, same-device health states
    health_keys = {k for k in found if k.startswith("device_")}
    for device_id in {found[k]["device_id"] for k in health_keys}:
        if "device_offline:" + device_id in found:
            found.pop("device_stale:" + device_id, None)
    evaluated.add("health")
    modules = config.get("modules", [])
    # The built-in signals are read first and the configured limits afterwards. Readings keep arriving during an evaluation,
    # so in the other order a signal could see a reading the limit check missed, and raise the same finding a second time.
    signals, failed = [], False
    for name, run in (("water", water_intelligence), ("energy", energy_intelligence)):
        if name not in modules:
            continue
        try:
            result = run(db, site, config, now)
        except Exception as error:
            failed = True
            log.warning("Intelligence evaluation failed for site %s (%s: %s); existing alerts are kept.", site.id, name, type(error).__name__)
            continue
        if result.get("status") != "ok":
            continue
        evaluated.add("intelligence")
        signals += result["signals"]
    if failed:
        evaluated.discard("intelligence")        # a partial evaluation must not count towards clearing any of its alerts
    for f in evaluate_site(db, site, config, now):
        key = "%s:%s:%s:%s" % (f["type"], f["device_id"], f["metric"], f.get("threshold_id", ""))
        found[key] = dict(source="analysis", type=f["type"], severity=f["severity"], title=_title(f), device_id=f["device_id"], evidence=f,
                          data_origin=f["data_origin"])
    evaluated.add("analysis")
    level_rules = defaultdict(list)          # (device, metric) -> crossed configured limits on the latest reading
    for hit in found.values():
        if hit["type"] == "threshold" and hit["evidence"]["basis"] == "latest observation":
            level_rules[(hit["device_id"], hit["evidence"]["metric"])].append(hit)
    for s in signals:
        # A built-in tank signal that restates a configured limit crossed by the same reading is one finding: the
        # configured alert stands, takes the higher severity and records the signal. Anything else stays separate.
        same = [hit for hit in level_rules.get((s["device_id"], s["metric"]), ())
                if hit["evidence"]["comparator"] in RESTATES.get(s["type"], ())]
        if same:
            hit = max(same, key=lambda h: RANK[h["severity"]])
            hit["severity"] = max(hit["severity"], s["severity"], key=RANK.get)
            hit["evidence"] = dict(hit["evidence"], also_detected=[s["type"]])
            continue
        found["intel:" + s["id"]] = dict(source="intelligence", type=s["type"], severity=s["severity"], title=s["title"], device_id=s["device_id"],
                                         asset_id=s.get("asset_id"), zone_id=s.get("zone_id"), evidence=s["evidence"] | dict(
                                             interpretation=s["interpretation"], observed_at=s["observed_at"]), data_origin=s["data_origin"])
    return found, evaluated


def _title(f):
    names = dict(stale_sensor="Sensor stale", uncalibrated="Sensor uncalibrated", calibration_expired="Calibration expired",
                 calibration_failed="Calibration failed", threshold="Configured threshold crossed")
    return "%s: %s" % (names.get(f["type"], f["type"]), f["metric"])


# ---------------------------------------------------------------------------------------- alert lifecycle
def record(db, alert, actor, action, **detail):
    db.add(MonAlertEvent(id=new_id(), tenant=alert.tenant, alert_id=alert.id, actor=actor, action=action, detail=detail or None))


def notify(db, alert, kind, now):
    """Persist one in-app notification and one pending delivery per matching channel. Idempotent per (alert, channel, seq)."""
    seq = db.scalar(select(func.count()).select_from(MonAlertEvent).where(MonAlertEvent.alert_id == alert.id, MonAlertEvent.tenant == alert.tenant))
    payload = dict(alert_id=alert.id, site_id=alert.site_id, type=alert.type, severity=alert.severity, title=alert.title, kind=kind,
                   status=alert.status, data_origin=alert.data_origin, escalation_level=alert.escalation_level, at=now.isoformat(),
                   occurrences=alert.occurrences)
    targets = [("inapp", "delivered")]
    for ch in db.scalars(select(MonChannel).where(MonChannel.tenant == alert.tenant, MonChannel.enabled.is_(True))):
        if RANK[alert.severity] >= RANK[ch.min_severity] and ch.site_id in (None, alert.site_id) and kind != "resolved":
            targets.append((ch.id, "pending"))
    for channel_id, status in targets:
        db.add(MonNotification(id=new_id(), tenant=alert.tenant, alert_id=alert.id, channel_id=channel_id, seq=seq, kind=kind, severity=alert.severity,
                               title=alert.title, payload=payload, status=status, next_attempt_at=now,
                               delivered_at=now if status == "delivered" else None))


def reconcile(db, site, schedule, now, found, evaluated):
    """Apply one evaluation to the persistent alerts. Returns counts."""
    counts = dict(opened=0, updated=0, suppressed=0, resolved=0, escalated=0)
    existing = {a.dedup_key: a for a in db.scalars(select(MonAlert).where(MonAlert.tenant == site.tenant, MonAlert.site_id == site.id))}
    for key, hit in found.items():
        alert = existing.get(key)
        if alert is None:
            alert = MonAlert(id=new_id(), tenant=site.tenant, site_id=site.id, dedup_key=key, source=hit["source"], type=hit["type"], severity=hit["severity"],
                             title=hit["title"][:200], evidence=hit["evidence"], device_id=hit.get("device_id"), asset_id=hit.get("asset_id"),
                             zone_id=hit.get("zone_id"), data_origin=hit["data_origin"], first_seen=now, last_seen=now, status="open")
            db.add(alert)
            db.flush()
            record(db, alert, "monitor", "opened", severity=alert.severity)
            notify(db, alert, "opened", now)
            counts["opened"] += 1
            continue
        if alert.status == "resolved":
            if alert.cooldown_until and as_utc(alert.cooldown_until) > now:
                alert.suppressed += 1
                counts["suppressed"] += 1
                continue
            alert.status, alert.reopened, alert.acknowledged_by, alert.acknowledged_at = "open", alert.reopened + 1, None, None
            alert.resolved_by = alert.resolved_at = alert.resolution_note = alert.cooldown_until = None
            alert.escalation_level, alert.escalated_at, alert.first_seen, alert.occurrences = 0, None, now, 0
            record(db, alert, "monitor", "reopened")
            kind = "opened"
        else:
            kind = "severity_raised" if RANK[hit["severity"]] > RANK[alert.severity] else None
        alert.severity = max(alert.severity, hit["severity"], key=RANK.get)
        alert.evidence, alert.title, alert.last_seen, alert.clear_streak = hit["evidence"], hit["title"][:200], now, 0
        alert.occurrences += 1
        counts["updated"] += 1
        if kind:
            record(db, alert, "monitor", kind, severity=alert.severity)
            notify(db, alert, kind, now)
    for key, alert in existing.items():
        if key in found or alert.status == "resolved" or alert.source not in evaluated:
            continue
        alert.clear_streak += 1
        if alert.clear_streak >= schedule.clear_after:
            alert.status, alert.resolved_by, alert.resolved_at = "resolved", "monitor", now
            alert.resolution_note = "Cleared automatically after %d clean evaluations." % alert.clear_streak
            alert.cooldown_until = now + timedelta(seconds=schedule.cooldown_s)
            record(db, alert, "monitor", "auto_resolved", clean_evaluations=alert.clear_streak)
            notify(db, alert, "resolved", now)
            counts["resolved"] += 1
    for alert in existing.values():
        limit = {"critical": schedule.escalate_critical_s, "warning": schedule.escalate_warning_s}.get(alert.severity)
        if alert.status == "open" and limit and alert.escalation_level < MAX_ESCALATION:
            since = as_utc(alert.escalated_at or alert.first_seen)
            if (now - since).total_seconds() >= limit:
                alert.escalation_level += 1
                alert.escalated_at = now
                record(db, alert, "monitor", "escalated", level=alert.escalation_level)
                notify(db, alert, "escalated", now)
                counts["escalated"] += 1
    return counts


def ensure_schedule(db, site, now=None):
    row = db.scalar(select(MonSchedule).where(MonSchedule.tenant == site.tenant, MonSchedule.site_id == site.id))
    if row is None:
        row = MonSchedule(id=new_id(), tenant=site.tenant, site_id=site.id, next_run_at=now or utc_now())
        db.add(row)
        db.flush()
    return row


def run_site(tenant, site_id, now=None, worker="manual", force=False):
    """Evaluate one site for the current interval window. Idempotent: a window is processed once; a crashed run's expired lease is retaken."""
    now = now or utc_now()
    with Session(engine) as db:
        site = db.scalar(select(Site).where(Site.id == site_id, Site.tenant == tenant))
        if site is None:
            raise HTTPException(404, "Site unavailable.")
        schedule = ensure_schedule(db, site)
        window = str(int(now.timestamp() // schedule.interval_s)) if not force else "m-" + new_id()[:30]          # the column holds 32 characters
        run = MonRun(site_id=site.id, window=window, tenant=tenant, status="running", worker=worker, lease_until=now + LEASE, started_at=now)
        try:
            with db.begin_nested():
                db.add(run)
                db.flush()
        except IntegrityError:
            run = db.get(MonRun, (site.id, window))
            if run.status == "done" or (run.status == "running" and as_utc(run.lease_until) > now):
                return dict(skipped=True, window=window, status=run.status)
            run.status, run.worker, run.lease_until, run.started_at = "running", worker, now + LEASE, now
        db.commit()
        try:
            config = current_config(db, site)
            found, evaluated = candidates(db, site, config.config, now)
            counts = reconcile(db, site, schedule, now, found, evaluated)
            run.status, run.finished_at, run.summary = "done", utc_now(), dict(counts, detections=len(found))
            schedule.last_run_at, schedule.last_status, schedule.last_error = now, "ok", None
            schedule.next_run_at = now + timedelta(seconds=schedule.interval_s)
            db.commit()
            return dict(skipped=False, window=window, status="done", **counts, detections=len(found))
        except Exception as error:
            db.rollback()
            run = db.get(MonRun, (site.id, window))
            run.status, run.finished_at, run.summary = "failed", utc_now(), dict(error=type(error).__name__)
            schedule = ensure_schedule(db, site)
            schedule.last_run_at, schedule.last_status, schedule.last_error = now, "failed", type(error).__name__
            schedule.next_run_at = now + timedelta(seconds=min(schedule.interval_s, 60))
            db.commit()
            log.warning("Monitoring evaluation failed for site %s: %s", site.id, type(error).__name__)
            return dict(skipped=False, window=window, status="failed", error=type(error).__name__)


# ------------------------------------------------------------------------------------------ delivery
def _signing_key(channel_id):
    master = os.getenv("REGEN_WEBHOOK_SIGNING_KEY", "")
    return hmac.new(master.encode(), channel_id.encode(), hashlib.sha256).hexdigest().encode() if master else None


def send_webhook(channel, note):
    body = json.dumps(dict(id=note.id, **note.payload), sort_keys=True).encode()
    headers = {"Content-Type": "application/json", "User-Agent": "REGEN-AI-notifier/1"}
    key = _signing_key(channel.id)
    if key:
        headers["X-Regen-Signature"] = "sha256=" + hmac.new(key, body, hashlib.sha256).hexdigest()
    response = netguard.post(channel.target, body, headers)       # validates, then connects to exactly the validated address
    if not 200 <= response.status_code < 300:
        raise RuntimeError("Receiver answered HTTP %d." % response.status_code)


def send_email(channel, note):
    host = os.getenv("REGEN_SMTP_HOST")
    if not host:
        raise RuntimeError("SMTP is not configured.")
    message = EmailMessage()
    message["Subject"] = "[RE:GEN AI %s] %s" % (note.severity.upper(), note.title)
    message["From"] = os.getenv("REGEN_SMTP_FROM", "regen@localhost")
    message["To"] = channel.target
    message.set_content("%s\n\nAlert %s (%s data). Review it in RE:GEN AI; this message is not a confirmed fault." % (note.title, note.alert_id, note.payload["data_origin"]))
    with smtplib.SMTP(host, int(os.getenv("REGEN_SMTP_PORT", "587")), timeout=10) as server:
        server.starttls(context=ssl.create_default_context())
        if os.getenv("REGEN_SMTP_USER"):
            server.login(os.environ["REGEN_SMTP_USER"], os.environ.get("REGEN_SMTP_PASSWORD", ""))
        server.send_message(message)


TRANSPORTS = {"webhook": send_webhook, "email": send_email}


def deliver_due(now=None, limit=50):
    """Attempt due external deliveries. Failures back off and finally become `dead`; in-app rows are never delivered externally."""
    now = now or utc_now()
    done = dict(delivered=0, retry=0, dead=0)
    with Session(engine) as db:
        due = db.scalars(select(MonNotification).where(MonNotification.status.in_(["pending", "failed"]), MonNotification.channel_id != "inapp",
                                                       MonNotification.next_attempt_at <= now).order_by(MonNotification.next_attempt_at).limit(limit)).all()
        for note in due:
            claimed = db.execute(update(MonNotification).where(MonNotification.id == note.id, MonNotification.next_attempt_at <= now,
                                                               MonNotification.status.in_(["pending", "failed"]))
                                 .values(attempts=MonNotification.attempts + 1, next_attempt_at=now + LEASE)
                                 .execution_options(synchronize_session=False))
            db.commit()
            if claimed.rowcount != 1:
                continue
            db.refresh(note)
            channel = db.scalar(select(MonChannel).where(MonChannel.id == note.channel_id, MonChannel.tenant == note.tenant))
            try:
                if channel is None or not channel.enabled:
                    raise RuntimeError("Channel removed or disabled.")
                TRANSPORTS[channel.kind](channel, note)
                note.status, note.delivered_at, note.last_error = "delivered", utc_now(), None
                done["delivered"] += 1
            except Exception as error:
                note.last_error = (type(error).__name__ + ": " + str(error))[:200]
                if note.attempts >= MAX_ATTEMPTS or isinstance(error, UnsafeDestination):
                    note.status = "dead"
                    done["dead"] += 1
                else:
                    note.status, note.next_attempt_at = "failed", now + timedelta(seconds=30 * 2 ** (note.attempts - 1))
                    done["retry"] += 1
            db.commit()
    return done


# --------------------------------------------------------------------------------------- worker cycle
def due_schedules(db, now):
    return db.execute(select(MonSchedule.tenant, MonSchedule.site_id).where(MonSchedule.enabled.is_(True), MonSchedule.next_run_at <= now)
                      .order_by(MonSchedule.next_run_at).limit(200)).all()


def heartbeat(worker, now, cycle=None, started=None):
    with Session(engine) as db:
        row = db.get(MonWorker, worker)
        if row is None:
            row = MonWorker(id=worker, started_at=started or now, last_beat=now, cycles=0)
            db.add(row)
        row.last_beat, row.cycles = now, row.cycles + (1 if cycle is not None else 0)
        if cycle is not None:
            row.last_cycle = cycle
        db.commit()


BEAT_EVERY_S = 30          # well inside the 120 s the health check allows


def cycle(worker="worker", now=None, maintenance_every=timedelta(minutes=15)):
    """One worker pass: new sites get schedules, due sites are evaluated, notifications are delivered, queued reports are built and rollups are refreshed every 15 minutes."""
    now = now or utc_now()
    summary = dict(sites=0, failed=0, skipped=0, deliveries=None, maintenance=0)
    with Session(engine) as db:
        for site in db.scalars(select(Site).where(~select(MonSchedule.id).where(MonSchedule.site_id == Site.id, MonSchedule.tenant == Site.tenant).exists())):
            ensure_schedule(db, site, now)
        db.commit()
        due = due_schedules(db, now)
        tenants = {t for (t,) in db.execute(select(Site.tenant).distinct())}
    for tenant, site_id in due:
        outcome = run_site(tenant, site_id, now, worker)
        summary["sites"] += 1
        summary["failed"] += outcome["status"] == "failed"
        summary["skipped"] += bool(outcome.get("skipped"))
    summary["deliveries"] = deliver_due(now)
    from core.reports import process_report_jobs          # imported here: reports depend on this module
    summary["reports"] = process_report_jobs(now=now)
    if int(now.timestamp() // maintenance_every.total_seconds()) != getattr(cycle, "_last_slot", None):
        cycle._last_slot = int(now.timestamp() // maintenance_every.total_seconds())
        began, rows, failures = time.monotonic(), Counter(), 0
        beaten = [began]

        def alive():
            if time.monotonic() - beaten[0] >= BEAT_EVERY_S:
                heartbeat(worker, utc_now())
                beaten[0] = time.monotonic()

        for tenant in tenants:
            try:
                rows.update(run_maintenance(tenant, now, alive))
                summary["maintenance"] += 1
            except Exception as error:
                failures += 1
                log.warning("Maintenance failed for a tenant (%s); it will be retried on the next pass.", type(error).__name__)
        purge_stale()
        log.info("maintenance pass: tenants=%d failed=%d rollups_written=%d raw_deleted=%d rollups_deleted=%d seconds=%.1f",
                 len(tenants), failures, rows["rollups_written"], rows["raw_deleted"], rows["rollups_deleted"], time.monotonic() - began)
    heartbeat(worker, now, summary)
    return summary


# ------------------------------------------------------------------------------------------------ API
def _view(a):
    return dict(id=a.id, site_id=a.site_id, type=a.type, severity=a.severity, status=a.status, title=a.title, evidence=a.evidence, device_id=a.device_id,
                asset_id=a.asset_id, zone_id=a.zone_id, data_origin=a.data_origin, first_seen=as_utc(a.first_seen).isoformat(), last_seen=as_utc(a.last_seen).isoformat(),
                occurrences=a.occurrences, reopened=a.reopened, suppressed=a.suppressed, assigned_to=a.assigned_to, acknowledged_by=a.acknowledged_by,
                acknowledged_at=as_utc(a.acknowledged_at).isoformat() if a.acknowledged_at else None, resolved_by=a.resolved_by,
                resolved_at=as_utc(a.resolved_at).isoformat() if a.resolved_at else None, resolution_note=a.resolution_note, escalation_level=a.escalation_level,
                work_order_id=a.work_order_id,
                note="An alert is an investigation signal, not a confirmed fault.")


def owned_alert(db, alert_id, member):
    alert = db.scalar(select(MonAlert).where(MonAlert.id == alert_id, MonAlert.tenant == member.tenant))
    if alert is None or not member.can(alert.site_id):
        raise HTTPException(404, "Alert unavailable.")
    return alert


@router.get("/alerts")
def list_alerts(member: Member = Depends(require_member), site_id: str | None = None, status: Literal["open", "acknowledged", "resolved", "active"] | None = None,
                severity: Literal["info", "warning", "critical"] | None = None, limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0)):
    with Session(engine) as db:
        query = select(MonAlert).where(MonAlert.tenant == member.tenant, member.scope(MonAlert.site_id))
        if site_id:
            query = query.where(MonAlert.site_id == site_id)
        if status == "active":
            query = query.where(MonAlert.status != "resolved")
        elif status:
            query = query.where(MonAlert.status == status)
        if severity:
            query = query.where(MonAlert.severity == severity)
        rows = db.scalars(query.order_by(MonAlert.last_seen.desc(), MonAlert.id).limit(limit).offset(offset)).all()
        return dict(alerts=[_view(a) for a in rows], limit=limit, offset=offset)


@router.get("/alerts/{alert_id}")
def get_alert(alert_id: str, member: Member = Depends(require_member)):
    with Session(engine) as db:
        alert = owned_alert(db, alert_id, member)
        history = db.scalars(select(MonAlertEvent).where(MonAlertEvent.alert_id == alert.id, MonAlertEvent.tenant == member.tenant)
                             .order_by(MonAlertEvent.at.desc(), MonAlertEvent.id)).all()
        deliveries = db.scalars(select(MonNotification).where(MonNotification.alert_id == alert.id, MonNotification.tenant == member.tenant)
                                .order_by(MonNotification.created_at.desc()).limit(100)).all()
        return dict(_view(alert), history=[dict(at=as_utc(e.at).isoformat(), actor=e.actor, action=e.action, detail=e.detail) for e in history],
                    deliveries=[_delivery(n) for n in deliveries])


def _delivery(n):
    return dict(id=n.id, channel_id=n.channel_id, kind=n.kind, status=n.status, attempts=n.attempts, last_error=n.last_error,
                created_at=as_utc(n.created_at).isoformat(), delivered_at=as_utc(n.delivered_at).isoformat() if n.delivered_at else None)


class Note(Input):
    note: str | None = Field(default=None, max_length=1000)


@router.post("/alerts/{alert_id}/acknowledge")
def acknowledge(alert_id: str, body: Note, member: Member = Depends(require_member)):
    with Session(engine) as db:
        alert = owned_alert(db, alert_id, member)
        if alert.status != "open":
            raise HTTPException(409, "Only an open alert can be acknowledged.")
        alert.status, alert.acknowledged_by, alert.acknowledged_at = "acknowledged", member.subject, utc_now()
        record(db, alert, member.subject, "acknowledged", note=body.note)
        db.commit()
        return _view(alert)


class Assign(Input):
    assignee: Name


@router.post("/alerts/{alert_id}/assign")
def assign(alert_id: str, body: Assign, member: Member = Depends(require_member)):
    admin(member)
    with Session(engine) as db:
        alert = owned_alert(db, alert_id, member)
        if alert.status == "resolved":
            raise HTTPException(409, "A resolved alert cannot be assigned.")
        alert.assigned_to = body.assignee
        record(db, alert, member.subject, "assigned", assignee=body.assignee)
        notify(db, alert, "assigned", utc_now())
        db.commit()
        return _view(alert)


@router.post("/alerts/{alert_id}/resolve")
def resolve(alert_id: str, body: Note, member: Member = Depends(require_member)):
    with Session(engine) as db:
        alert = owned_alert(db, alert_id, member)
        if alert.status == "resolved":
            raise HTTPException(409, "Alert is already resolved.")
        schedule = ensure_schedule(db, db.get(Site, alert.site_id))
        now = utc_now()
        alert.status, alert.resolved_by, alert.resolved_at, alert.resolution_note = "resolved", member.subject, now, body.note
        alert.cooldown_until = now + timedelta(seconds=schedule.cooldown_s)
        record(db, alert, member.subject, "resolved", note=body.note)
        db.commit()
        return _view(alert)


class MonitorConfig(Input):
    enabled: bool = True
    interval_s: int = Field(default=300, ge=60, le=86400)
    clear_after: int = Field(default=3, ge=1, le=20)
    cooldown_s: int = Field(default=1800, ge=0, le=604800)
    escalate_critical_s: int = Field(default=900, ge=60, le=604800)
    escalate_warning_s: int = Field(default=14400, ge=60, le=604800)


def _config_view(s):
    return dict(site_id=s.site_id, enabled=s.enabled, interval_s=s.interval_s, clear_after=s.clear_after, cooldown_s=s.cooldown_s,
                escalate_critical_s=s.escalate_critical_s, escalate_warning_s=s.escalate_warning_s,
                next_run_at=as_utc(s.next_run_at).isoformat(), last_run_at=as_utc(s.last_run_at).isoformat() if s.last_run_at else None,
                last_status=s.last_status, last_error=s.last_error)


@router.get("/sites/{site_id}")
def get_monitor(site_id: str, member: Member = Depends(require_member)):
    with Session(engine) as db:
        schedule = ensure_schedule(db, owned_site(db, site_id, member))
        db.commit()
        return _config_view(schedule)


@router.post("/sites/{site_id}")
def set_monitor(site_id: str, body: MonitorConfig, member: Member = Depends(require_member)):
    admin(member)
    with Session(engine) as db:
        schedule = ensure_schedule(db, owned_site(db, site_id, member))
        for key, value in body.model_dump().items():
            setattr(schedule, key, value)
        db.commit()
        log_access(member.tenant, member.subject, "monitoring_configured")
        return _config_view(schedule)


@router.post("/sites/{site_id}/run")
def run_now(site_id: str, member: Member = Depends(require_member)):
    admin(member)
    with Session(engine) as db:
        owned_site(db, site_id, member)
    return run_site(member.tenant, site_id, worker="api:" + member.subject, force=True)


@router.get("/notifications")
def inbox(member: Member = Depends(require_member), unread: bool = False, site_id: str | None = None, limit: int = Query(50, ge=1, le=200)):
    with Session(engine) as db:
        scope = [MonNotification.tenant == member.tenant, MonNotification.channel_id == "inapp"]
        if member.sites is not None:
            scope.append(MonNotification.payload["site_id"].as_string().in_(member.sites))
        if site_id:
            scope.append(MonNotification.payload["site_id"].as_string() == site_id)
        query = select(MonNotification).where(*scope)
        if unread:
            query = query.where(MonNotification.read_at.is_(None))
        rows = db.scalars(query.order_by(MonNotification.created_at.desc(), MonNotification.id).limit(limit)).all()
        unread_count = db.scalar(select(func.count()).select_from(MonNotification).where(*scope, MonNotification.read_at.is_(None)))
        return dict(unread=unread_count, notifications=[dict(id=n.id, alert_id=n.alert_id, kind=n.kind, severity=n.severity, title=n.title,
                                                              created_at=as_utc(n.created_at).isoformat(), read=n.read_at is not None,
                                                              data_origin=n.payload.get("data_origin")) for n in rows])


@router.post("/notifications/{note_id}/read")
def mark_read(note_id: str, member: Member = Depends(require_member)):
    with Session(engine) as db:
        note = db.scalar(select(MonNotification).where(MonNotification.id == note_id, MonNotification.tenant == member.tenant,
                                                       MonNotification.channel_id == "inapp"))
        if note is None or not member.can(note.payload.get("site_id")):
            raise HTTPException(404, "Notification unavailable.")
        note.read_at = note.read_at or utc_now()
        db.commit()
        return dict(id=note.id, read=True)


class ChannelInput(Input):
    kind: Literal["webhook", "email"]
    target: str = Field(min_length=3, max_length=500)
    label: Name
    min_severity: Literal["info", "warning", "critical"] = "warning"
    site_id: str | None = Field(default=None, max_length=32)


def allowed_email_domains():
    return {d.strip().lower() for d in os.getenv("REGEN_EMAIL_ALLOWED_DOMAINS", "").split(",") if d.strip()}


@router.post("/channels", status_code=201)
def create_channel(body: ChannelInput, member: Member = Depends(require_member)):
    admin(member)
    if member.sites is not None:
        raise HTTPException(403, "Notification channels need tenant-wide administration.")
    if body.kind == "webhook":
        try:
            check_outbound_url(body.target)
        except UnsafeDestination as error:
            raise HTTPException(422, str(error))
    else:
        domain = body.target.rpartition("@")[2].lower()
        if "@" not in body.target or any(c in body.target for c in " \r\n,;<>") or domain not in allowed_email_domains():
            raise HTTPException(422, "Email recipients must belong to a domain approved in REGEN_EMAIL_ALLOWED_DOMAINS.")
    with Session(engine) as db:
        if body.site_id:
            owned_site(db, body.site_id, member)
        channel = MonChannel(id=new_id(), tenant=member.tenant, created_by=member.subject, **body.model_dump())
        db.add(channel)
        db.commit()
        log_access(member.tenant, member.subject, "notification_channel_created")
        return dict(id=channel.id, kind=channel.kind, label=channel.label, min_severity=channel.min_severity, site_id=channel.site_id)


@router.get("/channels")
def list_channels(member: Member = Depends(require_member)):
    admin(member)
    if member.sites is not None:
        raise HTTPException(403, "Notification channels need tenant-wide administration.")
    with Session(engine) as db:
        rows = db.scalars(select(MonChannel).where(MonChannel.tenant == member.tenant).order_by(MonChannel.created_at)).all()
        # Targets are masked: a webhook URL can carry a secret path.
        return dict(channels=[dict(id=c.id, kind=c.kind, label=c.label, min_severity=c.min_severity, site_id=c.site_id, enabled=c.enabled,
                                   target=_mask(c)) for c in rows])


def _mask(channel):
    if channel.kind == "email":
        local, _, domain = channel.target.partition("@")
        return local[:1] + "***@" + domain
    return channel.target.split("/")[2] + "/…"


@router.delete("/channels/{channel_id}")
def delete_channel(channel_id: str, member: Member = Depends(require_member)):
    admin(member)
    if member.sites is not None:
        raise HTTPException(403, "Notification channels need tenant-wide administration.")
    with Session(engine) as db:
        channel = db.scalar(select(MonChannel).where(MonChannel.id == channel_id, MonChannel.tenant == member.tenant))
        if channel is None:
            raise HTTPException(404, "Channel unavailable.")
        channel.enabled = False
        db.execute(update(MonNotification).where(MonNotification.channel_id == channel.id, MonNotification.tenant == member.tenant,
                                                 MonNotification.status.in_(["pending", "failed"])).values(status="dead", last_error="Channel removed.")
                   .execution_options(synchronize_session=False))
        db.commit()
        return dict(id=channel.id, enabled=False)


@router.get("/health")
def monitoring_health(member: Member = Depends(require_member)):
    now = utc_now()
    with Session(engine) as db:
        workers = db.scalars(select(MonWorker).order_by(MonWorker.last_beat.desc()).limit(20)).all()
        deliveries = select(MonNotification.status, func.count()).where(MonNotification.tenant == member.tenant, MonNotification.channel_id != "inapp")
        if member.sites is not None:
            deliveries = deliveries.where(MonNotification.payload["site_id"].as_string().in_(member.sites))
        counts = dict(db.execute(deliveries.group_by(MonNotification.status)).all())
        overdue = db.scalar(select(func.count()).select_from(MonSchedule).where(MonSchedule.tenant == member.tenant, MonSchedule.enabled.is_(True),
                                                                                member.scope(MonSchedule.site_id), MonSchedule.next_run_at < now - timedelta(minutes=10)))
        failing = db.scalar(select(func.count()).select_from(MonSchedule).where(MonSchedule.tenant == member.tenant, member.scope(MonSchedule.site_id), MonSchedule.last_status == "failed"))
        beat = max((as_utc(w.last_beat) for w in workers), default=None)
        healthy = beat is not None and (now - beat).total_seconds() < 120
        return dict(status="ok" if healthy and not overdue else "degraded", worker_alive=healthy, last_heartbeat=beat.isoformat() if beat else None,
                    workers=[dict(id=w.id, last_beat=as_utc(w.last_beat).isoformat(), cycles=w.cycles) for w in workers],
                    overdue_sites=overdue, failing_sites=failing, external_deliveries=counts,
                    note="Monitoring is independent of dashboard requests and AI providers; an in-app inbox is always written first.")
