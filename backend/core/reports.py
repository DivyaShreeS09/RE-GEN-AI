"""Evidence-backed site report. Every figure is computed from stored observations, alerts, work orders or recorded outcomes."""
import logging
import os
import uuid
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import JSONResponse
from sqlalchemy import JSON, Column, DateTime, Index, Integer, String, and_, delete, func, or_, select, update
from sqlalchemy.orm import Session

from agents.benchmark_agent import compute_benchmark
from core.access import AccessRevoked, ensure_active, is_revoked
from core.auth import Member, expensive_member, require_member
from core.database import Base, engine, log_access
from core.facility import Site, current_config, owned_site
from core.hardware import HwCalibration, HwDevice, as_utc, device_health, local_days, SeriesWindow, period_summary, utc_now
from core.intelligence import combined_status, energy_intelligence, hourly, origin, water_intelligence
from core.monitoring import MonAlert
from core.recovery import Input
from core.workorders import Outcome, WorkOrder, category_totals, outcome_view

router = APIRouter(prefix="/v1", tags=["Reports"])
RESOURCES = {"water_volume": ("water", "L"), "electricity_energy": ("electricity", "kWh"), "solar_energy": ("solar", "kWh"), "waste_weight": ("waste", "kg")}
MAX_DAYS = 92


def totals(db, site, zone, start, end, now, detail=True):
    """Per-meter consumption for the period with its measurement coverage. Child meters (declaring a parent) are excluded from
    the site total so nothing is counted twice. A meter with no data has no total, never zero."""
    devices = db.scalars(select(HwDevice).where(HwDevice.site_id == site.id, HwDevice.tenant == site.tenant, HwDevice.status == "active")
                         .order_by(HwDevice.name, HwDevice.id)).all()
    pairs = [(d, m) for d in devices for m in d.metrics if m["quantity"] in RESOURCES and m["kind"] in ("counter", "interval")]
    load = SeriesWindow(db, site.tenant, pairs, start, end, now)
    first, last = start.astimezone(zone).date(), (end - timedelta(seconds=1)).astimezone(zone).date()
    wanted = int((end - start).total_seconds() // 3600)                 # 23 or 25 for a daylight-saving day
    meters, grouped = [], {}
    for device, defn in pairs:
        resource, unit = RESOURCES[defn["quantity"]]
        buckets = load[(device.id, defn["key"])]
        summary = period_summary(buckets, defn["kind"], start, end)
        days = local_days(buckets, defn["kind"], zone, first, last) if detail else {}      # per-meter breakdown, only for reports
        cells = hourly(db, device, defn, start, end, zone, now, buckets) if detail else {}
        value = None if summary["total"] is None else round(summary["total"], 3)
        meters.append(dict(device_id=device.id, device_name=device.name, metric=defn["key"], resource=resource, unit=unit, total=value,
                           status=summary["status"], coverage=summary["coverage"], completeness=summary["coverage"],
                           coverage_basis="configured_interval" if defn.get("expected_interval_s") else "assumed_hourly",
                           days_complete=sum(d["status"] == "complete" for d in days.values()), days_in_period=len(days),
                           hours_with_data=len(cells), hours_in_period=wanted, source=defn.get("source"),
                           counted_in_site_total=not defn.get("parent"), data_origin=origin(device),
                           flags=summary["flags"], counter_resets=summary["resets"]))
        if not defn.get("parent"):
            grouped.setdefault((resource, unit), []).append(meters[-1])
    site_totals = []
    for (resource, unit), rows in sorted(grouped.items()):
        measured = [r["total"] for r in rows if r["total"] is not None]
        status = combined_status(r["status"] for r in rows)
        site_totals.append(dict(resource=resource, unit=unit, total=round(sum(measured), 3) if measured else None, status=status,
                                coverage=round(sum(r["coverage"] for r in rows) / len(rows), 4), meters=len(rows),
                                meters_without_data=len(rows) - len(measured),
                                meaning={"complete": "Measured total.", "estimated": "Total with reconstructed or uncertain readings; see flags.",
                                         "partial": "Lower bound of what was measured; NOT the consumption of the whole period.",
                                         "unavailable": "No measurement in this period."}[status]))
    return meters, site_totals


def intensity(config, site_totals, days):
    """Consumption per configured denominator per day, only from complete or estimated totals and a positive, sourced denominator."""
    context = config.get("operating_context") or {}
    value = context.get("value")
    if not value or value <= 0 or not context.get("denominator"):
        return dict(status="unavailable", needs=["A positive operating-context denominator with its source in the site configuration."])
    items = []
    for row in site_totals:
        usable = row["status"] in ("complete", "estimated") and row["total"] is not None and row["resource"] != "solar"
        items.append(dict(resource=row["resource"], status=row["status"] if usable else "unavailable",
                          value=round(row["total"] / value / days, 6) if usable else None,
                          unit="%s per %s per day" % (row["unit"], context["denominator"]),
                          reason=None if usable else "The period total is not complete, so no intensity is derived."))
    return dict(status="ok", denominator=context["denominator"], denominator_value=value, denominator_source=context.get("source"),
                days=days, items=items)


# Facility types with a published per-unit reference, and the words the site's denominator must contain for it to apply.
PEER_GROUPS = {"university": ("University / College", ("student", "person", "occupant", "resident")),
               "hotel": ("Hotel / Hospitality", ("room",)), "hospital": ("Hospital / Healthcare", ("bed",)),
               "office": ("Office / Corporate", ("employee", "person", "occupant")),
               "industrial": ("Industrial Facility", ("employee", "person", "worker", "occupant"))}


def benchmark(config, site_totals, days):
    """Intensity from the site's own denominator, plus a reference comparison only where a suitable published reference exists."""
    own = intensity(config, site_totals, days)

    def unavailable(*needs):
        return dict(intensity=own, comparison=dict(status="unavailable", needs=list(needs)))

    if own["status"] != "ok":
        return unavailable(*own["needs"])
    group = PEER_GROUPS.get(config["facility_type"])
    if group is None:
        return unavailable("No published reference is included for the %s facility type." % config["facility_type"])
    name, words = group
    if not any(word in own["denominator"].lower() for word in words):
        return unavailable("The reference is per %s; the configured denominator is '%s'." % (words[0], own["denominator"]))
    complete = {row["resource"]: row["total"] for row in site_totals if row["status"] in ("complete", "estimated") and row["total"] is not None}
    found = compute_benchmark(name, own["denominator_value"], complete.get("water", 0), complete.get("electricity", 0), days)
    items = {key: found[key] if resource in complete else dict(available=False, reason="No complete period total.")
             for key, resource in (("water", "water"), ("energy", "electricity"))}
    return dict(intensity=own, comparison=dict(status="ok" if any(i["available"] for i in items.values()) else "unavailable",
                needs=[i["reason"] for i in items.values() if not i["available"]], reference_group=name, **items,
                source=found["reference_source"], last_verified=found["reference_last_verified"], disclaimer=found["disclaimer"]))


@router.get("/sites/{site_id}/report")
def site_report(site_id: str, member: Member = Depends(expensive_member), start: date | None = None, end: date | None = None):
    """Report for whole local days [start, end]. Defaults to the last 7 complete days."""
    with Session(engine) as db:
        site = owned_site(db, site_id, member)
        start, end = period(current_config(db, site), start, end)
        return build_report(db, site, member.subject, start, end)


def period(cfg, start, end):
    today = utc_now().astimezone(ZoneInfo(cfg.config["timezone"])).date()
    end = end or today - timedelta(days=1)
    start = start or end - timedelta(days=6)
    if end < start or (end - start).days + 1 > MAX_DAYS or end >= today:
        raise HTTPException(422, "Choose whole completed local days, at most %d." % MAX_DAYS)
    return start, end


# ------------------------------------------------------------------------------------- background reports
class ReportJob(Base):
    __tablename__ = "report_jobs"
    __table_args__ = (Index("ix_report_job_due", "status", "created_at"), Index("ix_report_job_site", "tenant", "site_id", "created_at"))
    id = Column(String(32), primary_key=True)
    tenant = Column(String(128), nullable=False)
    site_id = Column(String(32), nullable=False)
    requested_by = Column(String(128), nullable=False)
    status = Column(String(8), nullable=False, default="queued")           # queued, running, done, failed, refused
    progress = Column(Integer, nullable=False, default=0)
    start = Column(String(10), nullable=False)
    end = Column(String(10), nullable=False)
    attempts = Column(Integer, nullable=False, default=0)
    lease_until = Column(DateTime(timezone=True))
    result = Column(JSON)
    error = Column(String(200))
    created_at = Column(DateTime(timezone=True), nullable=False, default=utc_now)
    finished_at = Column(DateTime(timezone=True))


JOB_LEASE, JOB_ATTEMPTS, JOB_PENDING_PER_SITE, JOB_KEEP = timedelta(minutes=10), 3, 5, timedelta(days=30)


def manual_workers():
    """Hosted staging without a background worker: REGEN_WORKERS=manual. Nothing runs continuously; work the member asks for is
    done at the request, under that member's authorization, instead of waiting in a queue nobody serves."""
    return os.getenv("REGEN_WORKERS", "continuous") == "manual"


def job_view(job):
    return dict(id=job.id, site_id=job.site_id, status=job.status, progress=job.progress, start=job.start, end=job.end,
                requested_by=job.requested_by, error=job.error, created_at=as_utc(job.created_at).isoformat(),
                finished_at=as_utc(job.finished_at).isoformat() if job.finished_at else None,
                download="/v1/report-jobs/%s/result" % job.id if job.status == "done" else None)


class ReportRequest(Input):
    start: date | None = None
    end: date | None = None


@router.post("/sites/{site_id}/report-jobs", status_code=202)
def request_report(site_id: str, body: ReportRequest, member: Member = Depends(expensive_member)):
    """Queue a report for the monitoring worker; poll the job and download the result when it is done."""
    with Session(engine) as db:
        site = owned_site(db, site_id, member)
        if is_revoked(db, member.tenant, member.subject, site.id):
            raise HTTPException(403, "Background work is not available: access was withdrawn.")
        start, end = period(current_config(db, site), body.start, body.end)
        pending = db.scalars(select(ReportJob).where(ReportJob.tenant == member.tenant, ReportJob.site_id == site.id,
                                                     ReportJob.status.in_(["queued", "running"]))).all()
        for job in pending:
            if (job.start, job.end) == (start.isoformat(), end.isoformat()):
                return job_view(job)
        if len(pending) >= JOB_PENDING_PER_SITE:
            raise HTTPException(429, "Too many reports are already queued for this site.", headers={"Retry-After": "60"})
        job = ReportJob(id=uuid.uuid4().hex, tenant=member.tenant, site_id=site.id, requested_by=member.subject,
                        start=start.isoformat(), end=end.isoformat())
        db.add(job)
        db.commit()
        log_access(member.tenant, member.subject, "report_requested")
        view = job_view(job)
    if manual_workers():
        process_report_jobs(only=view["id"])
        with Session(engine) as db:
            return job_view(db.get(ReportJob, view["id"]))
    return view


def owned_job(db, job_id, member):
    job = db.scalar(select(ReportJob).where(ReportJob.id == job_id, ReportJob.tenant == member.tenant))
    if job is None or not member.can(job.site_id):
        raise HTTPException(404, "Report unavailable.")
    return job


@router.get("/sites/{site_id}/report-jobs")
def list_report_jobs(site_id: str, member: Member = Depends(require_member), limit: int = Query(20, ge=1, le=100)):
    with Session(engine) as db:
        site = owned_site(db, site_id, member)
        rows = db.scalars(select(ReportJob).where(ReportJob.tenant == member.tenant, ReportJob.site_id == site.id)
                          .order_by(ReportJob.created_at.desc()).limit(limit))
        return dict(jobs=[job_view(j) for j in rows])


@router.get("/report-jobs/{job_id}")
def read_report_job(job_id: str, member: Member = Depends(require_member)):
    with Session(engine) as db:
        return job_view(owned_job(db, job_id, member))


@router.get("/report-jobs/{job_id}/result")
def download_report(job_id: str, member: Member = Depends(require_member)):
    with Session(engine) as db:
        job = owned_job(db, job_id, member)
        if job.status != "done":
            raise HTTPException(409, "The report is not ready.")
        result, name = job.result, "regen-report-%s_%s.json" % (job.start, job.end)
    log_access(member.tenant, member.subject, "report_downloaded")      # after the read transaction has ended
    return JSONResponse(result, headers={"Content-Disposition": "attachment; filename=" + name})


def process_report_jobs(limit=3, now=None, only=None):
    """Worker side. A job is claimed with a lease; an interrupted job is retaken after it expires, at most JOB_ATTEMPTS times."""
    now = now or utc_now()
    done = dict(done=0, failed=0)
    refused = []
    claimable = or_(ReportJob.status == "queued", and_(ReportJob.status == "running", ReportJob.lease_until < now))
    with Session(engine) as db:
        db.execute(delete(ReportJob).where(ReportJob.finished_at < now - JOB_KEEP))
        db.commit()
        pick = select(ReportJob.id).where(claimable)
        if only:
            pick = pick.where(ReportJob.id == only)
        ids = db.scalars(pick.order_by(ReportJob.created_at).limit(limit)).all()
    for job_id in ids:
        with Session(engine) as db:
            claimed = db.execute(update(ReportJob).where(ReportJob.id == job_id, claimable).values(
                status="running", progress=10, lease_until=now + JOB_LEASE, attempts=ReportJob.attempts + 1)
                .execution_options(synchronize_session=False))
            db.commit()
            if claimed.rowcount != 1:
                continue
            job = db.get(ReportJob, job_id)
            try:
                if job.attempts > JOB_ATTEMPTS:
                    raise RuntimeError("Gave up after repeated interruptions.")
                # A user-initiated job is authorized by the server when it runs, and again before its result is stored.
                ensure_active(db, job.tenant, job.requested_by, job.site_id, job.created_at)
                site = db.scalar(select(Site).where(Site.id == job.site_id, Site.tenant == job.tenant))
                job.result = build_report(db, site, job.requested_by, date.fromisoformat(job.start), date.fromisoformat(job.end))
                ensure_active(db, job.tenant, job.requested_by, job.site_id, job.created_at)
                job.status, job.progress, job.error = "done", 100, None
                done["done"] += 1
            except AccessRevoked:
                db.rollback()
                job = db.get(ReportJob, job_id)
                job.status, job.result, job.error = "refused", None, "Not produced: the requesting member's access was withdrawn."
                done["refused"] = done.get("refused", 0) + 1
                refused.append((job.tenant, job.requested_by))
            except Exception as error:
                db.rollback()
                job = db.get(ReportJob, job_id)
                job.status, job.error = "failed", "Report generation failed (%s)." % type(error).__name__
                done["failed"] += 1
                logging.getLogger("regen.reports").warning("report job %s failed on attempt %d (%s)", job_id, job.attempts, type(error).__name__)
            job.finished_at = utc_now()
            db.commit()
    for tenant, subject in refused:
        log_access(tenant, subject, "report_refused_revoked")
    return done


def build_report(db, site, requested_by, start, end):
    cfg = current_config(db, site)
    zone = ZoneInfo(cfg.config["timezone"])
    now = utc_now()
    begin = datetime.combine(start, time.min, tzinfo=zone).astimezone(timezone.utc)
    until = datetime.combine(end + timedelta(days=1), time.min, tzinfo=zone).astimezone(timezone.utc)
    meters, site_totals = totals(db, site, zone, begin, until, min(now, until))
    devices = []
    for device in db.scalars(select(HwDevice).where(HwDevice.site_id == site.id, HwDevice.tenant == site.tenant).order_by(HwDevice.name, HwDevice.id)):
        health = device_health(db, device, now)
        cal = db.scalar(select(func.max(HwCalibration.valid_until)).where(HwCalibration.device_id == device.id, HwCalibration.tenant == site.tenant,
                                                                        HwCalibration.status == "pass"))
        devices.append(dict(id=device.id, name=device.name, status=health["status"], last_seen=health["last_seen"], data_origin=health["data_origin"],
                            calibration_valid_until=as_utc(cal).isoformat() if cal else None, metrics=[m["key"] for m in device.metrics]))
    alerts = db.scalars(select(MonAlert).where(MonAlert.tenant == site.tenant, MonAlert.site_id == site.id, MonAlert.first_seen < until,
                                               MonAlert.last_seen >= begin).order_by(MonAlert.last_seen.desc()).limit(200)).all()
    alert_ids = [a.id for a in alerts]
    orders = db.scalars(select(WorkOrder).where(WorkOrder.tenant == site.tenant, WorkOrder.site_id == site.id, or_(
        and_(WorkOrder.created_at < until, WorkOrder.updated_at >= begin), WorkOrder.alert_id.in_(alert_ids))).order_by(WorkOrder.updated_at.desc()).limit(200)).all()
    outcomes = db.scalars(select(Outcome).where(Outcome.tenant == site.tenant, Outcome.site_id == site.id, Outcome.period_end >= start.isoformat(),
                                                Outcome.period_start <= end.isoformat()).order_by(Outcome.created_at.desc()).limit(500)).all()
    by_category = category_totals(outcomes)
    intelligence = {name: run(db, site, cfg.config, min(now, until), min(30, max(2, (end - start).days + 1)))
                    for name, run in (("water", water_intelligence), ("energy", energy_intelligence))}
    simulated = site.data_origin == "simulated"
    return dict(
        site=dict(id=site.id, name=site.name, facility_type=site.facility_type, data_origin=site.data_origin, timezone=cfg.config["timezone"], currency=cfg.config["currency"],
                  config_version=cfg.version),
        period=dict(start=start.isoformat(), end=end.isoformat(), days=(end - start).days + 1), generated_at=now.isoformat(), generated_by=requested_by,
        banner="SIMULATED DATA: produced by the RE:GEN AI simulator; not evidence of any physical facility." if simulated else None,
        devices=devices, consumption=dict(meters=meters, site_totals=site_totals,
                                          method="Sums of measured consumption over the exact local period; child meters excluded from site totals to avoid double counting. Status and coverage state how much of the period the readings evidence."),
        **benchmark(cfg.config, site_totals, (end - start).days + 1),
        alerts=dict(total=len(alerts), by_severity={s: sum(a.severity == s for a in alerts) for s in ("critical", "warning", "info")},
                    by_status={s: sum(a.status == s for a in alerts) for s in ("open", "acknowledged", "resolved")},
                    items=[dict(id=a.id, type=a.type, severity=a.severity, status=a.status, title=a.title, first_seen=as_utc(a.first_seen).isoformat(),
                                occurrences=a.occurrences, work_order_id=a.work_order_id, data_origin=a.data_origin) for a in alerts[:50]]),
        work_orders=dict(total=len(orders), by_status={s: sum(o.status == s for o in orders) for s in sorted({o.status for o in orders})},
                         items=[dict(id=o.id, title=o.title, status=o.status, priority=o.priority, assigned_to=o.assigned_to, alert_id=o.alert_id,
                                     verified=bool(o.verification), data_origin=o.data_origin) for o in orders[:50]]),
        outcomes=dict(items=[outcome_view(o) for o in outcomes[:100]], totals_minor_by_category=by_category,
                      note="Categories are never combined; verified savings come only from measured before/after comparisons."),
        intelligence={k: dict(status=v["status"], signals=[dict(id=s["id"], type=s["type"], severity=s["severity"], title=s["title"]) for s in v.get("signals", [])],
                              needs=v.get("needs"),
                              baseline_excess=[dict(device_id=m["device_id"], metric=m["metric"], unit=m["unit"], **m["baseline_excess"])
                                               for m in v.get("meters", []) if m.get("baseline_excess")]) for k, v in intelligence.items()},
        limitations=["Findings are investigation signals for staff review, not confirmed faults or savings.",
                     "Totals cover only metered streams registered for this site; unmetered use is not estimated.",
                     "Partial totals are lower bounds, not period consumption; missing time is never filled in or treated as zero."])
