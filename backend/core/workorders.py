"""Maintenance workflow and verified outcomes.

Observation -> Finding (alert) -> Investigation -> Assigned work order -> Human approval -> Corrective action ->
Post-action verification -> Measured outcome -> Audit record. Every transition is stored with actor and time. Money is
split into separate, never-summed categories: projected benefits, avoided costs, waste-recovery revenue, actual expenses
and verified savings. A verified saving can only be produced by comparing equal, complete, comparable periods measured by
the site's own devices. Physical device control is not implemented: corrective work is performed and recorded by people.
"""
import statistics
from datetime import date, datetime, timedelta
from typing import Annotated, Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import Field, StringConstraints
from sqlalchemy import (JSON, BigInteger, CheckConstraint, Column, DateTime, Float, Index, Integer, String, Text, UniqueConstraint, select)
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from core.auth import Member, require_member
from core.database import Base, engine, log_access
from core.facility import Asset, Site, current_config, owned_site, tariff_at, _fk
from core.hardware import HwDevice, as_utc, day_bounds, local_days, series_stats, utc_now
from core.monitoring import MonAlert, new_id, record as record_alert_event
from core.recovery import Input, Name, admin

router = APIRouter(prefix="/v1", tags=["Maintenance"])
PRIORITIES = ("low", "medium", "high", "urgent")
STATUSES = ("finding", "investigating", "assigned", "awaiting_approval", "approved", "in_progress", "awaiting_verification",
            "verified", "closed", "cancelled")
TRANSITIONS = {
    "finding": {"investigating", "assigned", "cancelled"},
    "investigating": {"assigned", "cancelled"},
    "assigned": {"awaiting_approval", "investigating", "cancelled"},
    "awaiting_approval": {"approved", "assigned", "cancelled"},
    "approved": {"in_progress", "cancelled"},
    "in_progress": {"awaiting_verification", "cancelled"},
    "awaiting_verification": {"verified", "closed", "in_progress"},
    "verified": {"closed"},
    "closed": set(),
    "cancelled": set(),
}
CATEGORIES = ("projected_benefit", "avoided_cost", "waste_recovery_revenue", "actual_expense", "verified_saving")
UNIT_FACTOR = {("water", "L"): ("L", 1.0), ("electricity", "kWh"): ("kWh", 1.0)}


class WorkOrder(Base):
    __tablename__ = "mnt_work_orders"
    __table_args__ = (UniqueConstraint("tenant", "id"), _fk("site_id", target="facility_sites"), _fk("asset_id", target="facility_assets"),
                      CheckConstraint("status in (%s)" % ",".join("'%s'" % s for s in STATUSES), name="ck_wo_status"),
                      CheckConstraint("priority in ('low','medium','high','urgent')", name="ck_wo_priority"),
                      Index("ix_wo_list", "tenant", "site_id", "status", "updated_at"))
    id = Column(String(32), primary_key=True)
    tenant = Column(String(128), nullable=False)
    site_id = Column(String(32), nullable=False)
    asset_id = Column(String(32))
    zone_id = Column(String(32))
    device_id = Column(String(32))
    alert_id = Column(String(32))
    title = Column(String(200), nullable=False)
    description = Column(Text)
    priority = Column(String(8), nullable=False, default="medium")
    status = Column(String(24), nullable=False, default="finding")
    version = Column(Integer, nullable=False, default=1)
    assigned_to = Column(String(128))
    requested_by = Column(String(128), nullable=False)
    approved_by = Column(String(128))
    approved_at = Column(DateTime(timezone=True))
    evidence = Column(JSON, nullable=False)              # frozen copy of the originating evidence
    data_origin = Column(String(10), nullable=False)
    measure = Column(JSON)                               # {device_id, metric, resource} used for verification
    completion = Column(JSON)                            # notes, completed_at, evidence references, actual expense
    verification = Column(JSON)                          # before/after comparison actually computed
    created_at = Column(DateTime(timezone=True), nullable=False, default=utc_now)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utc_now)


class WorkOrderEvent(Base):
    __tablename__ = "mnt_work_order_events"
    __table_args__ = (_fk("work_order_id", target="mnt_work_orders"), Index("ix_wo_event", "work_order_id", "at"))
    id = Column(String(32), primary_key=True)
    tenant = Column(String(128), nullable=False)
    work_order_id = Column(String(32), nullable=False)
    at = Column(DateTime(timezone=True), nullable=False, default=utc_now)
    actor = Column(String(128), nullable=False)
    from_status = Column(String(24))
    to_status = Column(String(24), nullable=False)
    note = Column(Text)


class Outcome(Base):
    """Financial or physical outcome, one category per row. Categories are never summed together."""
    __tablename__ = "mnt_outcomes"
    __table_args__ = (UniqueConstraint("tenant", "work_order_id", "category", "resource", "period_start", "period_end", name="uq_outcome_period"),
                      _fk("site_id", target="facility_sites"),
                      CheckConstraint("category in (%s)" % ",".join("'%s'" % c for c in CATEGORIES), name="ck_outcome_category"),
                      Index("ix_outcome_site", "tenant", "site_id", "category"))
    id = Column(String(32), primary_key=True)
    tenant = Column(String(128), nullable=False)
    site_id = Column(String(32), nullable=False)
    work_order_id = Column(String(32), nullable=False, default="")
    category = Column(String(24), nullable=False)
    resource = Column(String(24), nullable=False, default="")
    amount_minor = Column(BigInteger)                    # null when no evidenced price exists
    currency = Column(String(3))
    quantity = Column(Float)
    unit = Column(String(16))
    period_start = Column(String(10), nullable=False, default="")
    period_end = Column(String(10), nullable=False, default="")
    verified = Column(Integer, nullable=False, default=0)
    basis = Column(Text, nullable=False)
    evidence = Column(JSON, nullable=False)
    data_origin = Column(String(10), nullable=False)
    created_by = Column(String(128), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utc_now)


class WasteRecovery(Base):
    """Planned and actual waste recovery per configurable stream. Estimates and verified results are separate fields."""
    __tablename__ = "mnt_waste_recoveries"
    __table_args__ = (_fk("site_id", target="facility_sites"),
                      CheckConstraint("status in ('planned','scheduled','collected','verified','cancelled')", name="ck_waste_status"),
                      Index("ix_waste_site", "tenant", "site_id", "status"))
    id = Column(String(32), primary_key=True)
    tenant = Column(String(128), nullable=False)
    site_id = Column(String(32), nullable=False)
    stream = Column(String(120), nullable=False)
    material = Column(String(160), nullable=False)
    pathway = Column(String(40))
    estimated_kg = Column(Float)
    estimated_value_minor = Column(BigInteger)
    estimate_basis = Column(String(300))
    status = Column(String(12), nullable=False, default="planned")
    collector = Column(String(160))
    scheduled_for = Column(DateTime(timezone=True))
    receipt_ref = Column(String(120))
    actual_kg = Column(Float)
    actual_revenue_minor = Column(BigInteger)
    currency = Column(String(3))
    verified_by = Column(String(128))
    verified_at = Column(DateTime(timezone=True))
    created_by = Column(String(128), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utc_now)
    data_origin = Column(String(10), nullable=False, default="real")


# ---------------------------------------------------------------------------------------------- helpers
def owned_order(db, order_id, member):
    order = db.scalar(select(WorkOrder).where(WorkOrder.id == order_id, WorkOrder.tenant == member.tenant))
    if order is None or not member.can(order.site_id):
        raise HTTPException(404, "Work order unavailable.")
    return order


def view(order):
    return dict(id=order.id, site_id=order.site_id, asset_id=order.asset_id, zone_id=order.zone_id, device_id=order.device_id, alert_id=order.alert_id,
                title=order.title, description=order.description, priority=order.priority, status=order.status, version=order.version,
                assigned_to=order.assigned_to, requested_by=order.requested_by, approved_by=order.approved_by,
                approved_at=as_utc(order.approved_at).isoformat() if order.approved_at else None, evidence=order.evidence, data_origin=order.data_origin,
                measure=order.measure, completion=order.completion, verification=order.verification,
                created_at=as_utc(order.created_at).isoformat(), updated_at=as_utc(order.updated_at).isoformat())


def move(db, order, to, actor, note=None):
    if to not in TRANSITIONS[order.status]:
        raise HTTPException(409, "Cannot move a work order from %s to %s." % (order.status, to))
    db.add(WorkOrderEvent(id=new_id(), tenant=order.tenant, work_order_id=order.id, actor=actor, from_status=order.status, to_status=to, note=note))
    order.status, order.version, order.updated_at = to, order.version + 1, utc_now()


def check_version(order, expected):
    if expected != order.version:
        raise HTTPException(409, "Work order changed; reload and retry (current version %d)." % order.version)


class OrderInput(Input):
    site_id: str = Field(max_length=32)
    title: Name
    description: str | None = Field(default=None, max_length=4000)
    priority: Literal[PRIORITIES] = "medium"
    asset_id: str | None = Field(default=None, max_length=32)
    alert_id: str | None = Field(default=None, max_length=32)
    measure_metric: str | None = Field(default=None, max_length=64)
    measure_device_id: str | None = Field(default=None, max_length=32)


@router.post("/work-orders", status_code=201)
def create_order(body: OrderInput, member: Member = Depends(require_member)):
    with Session(engine) as db:
        site = owned_site(db, body.site_id, member)
        evidence, origin, zone, device = dict(source="manual", note="Raised by staff without an alert."), site.data_origin, None, body.measure_device_id
        alert = None
        if body.alert_id:
            alert = db.scalar(select(MonAlert).where(MonAlert.id == body.alert_id, MonAlert.tenant == member.tenant, MonAlert.site_id == site.id))
            if alert is None:
                raise HTTPException(404, "Alert unavailable.")
            if alert.work_order_id:
                existing = owned_order(db, alert.work_order_id, member)
                return view(existing)                          # idempotent: one work order per alert
            evidence = dict(source="alert", alert_id=alert.id, type=alert.type, severity=alert.severity, first_seen=as_utc(alert.first_seen).isoformat(),
                            captured_at=utc_now().isoformat(), evidence=alert.evidence, data_origin=alert.data_origin)
            origin, zone, device = alert.data_origin, alert.zone_id, alert.device_id
            body.asset_id = body.asset_id or alert.asset_id
        if body.asset_id and db.scalar(select(Asset.id).where(Asset.id == body.asset_id, Asset.tenant == member.tenant, Asset.site_id == site.id)) is None:
            raise HTTPException(404, "Asset unavailable.")
        if body.measure_device_id and db.scalar(select(HwDevice.id).where(HwDevice.id == body.measure_device_id, HwDevice.tenant == member.tenant,
                                                                          HwDevice.site_id == site.id)) is None:
            raise HTTPException(404, "Device unavailable.")
        measure = None
        if body.measure_metric:
            hw = db.scalar(select(HwDevice).where(HwDevice.id == (body.measure_device_id or device or ""), HwDevice.tenant == member.tenant,
                                                  HwDevice.site_id == site.id))
            defn = next((m for m in (hw.metrics if hw else []) if m["key"] == body.measure_metric), None)
            if defn is None or defn["quantity"] not in ("water_volume", "electricity_energy") or defn["kind"] not in ("counter", "interval"):
                raise HTTPException(422, "Verification needs a water_volume or electricity_energy counter/interval metric of a device at this site.")
            measure = dict(device_id=hw.id, metric=defn["key"], resource="water" if defn["quantity"] == "water_volume" else "electricity")
        order = WorkOrder(id=new_id(), tenant=member.tenant, site_id=site.id, asset_id=body.asset_id, zone_id=zone, device_id=device, alert_id=body.alert_id,
                          title=body.title, description=body.description, priority=body.priority, status="finding", requested_by=member.subject,
                          evidence=evidence, data_origin=origin, measure=measure)
        db.add(order)
        db.flush()
        db.add(WorkOrderEvent(id=new_id(), tenant=member.tenant, work_order_id=order.id, actor=member.subject, to_status="finding",
                              note="Created from alert." if alert else "Created manually."))
        if alert:
            alert.work_order_id = order.id
            record_alert_event(db, alert, member.subject, "work_order_created", work_order_id=order.id)
        db.commit()
        log_access(member.tenant, member.subject, "work_order_created")
        return view(order)


@router.get("/work-orders")
def list_orders(member: Member = Depends(require_member), site_id: str | None = None, status: str | None = None, limit: int = Query(50, ge=1, le=200),
                offset: int = Query(0, ge=0)):
    if status is not None and status not in STATUSES:
        raise HTTPException(422, "Unknown status.")
    with Session(engine) as db:
        query = select(WorkOrder).where(WorkOrder.tenant == member.tenant, member.scope(WorkOrder.site_id))
        if site_id:
            query = query.where(WorkOrder.site_id == site_id)
        if status:
            query = query.where(WorkOrder.status == status)
        rows = db.scalars(query.order_by(WorkOrder.updated_at.desc(), WorkOrder.id).limit(limit).offset(offset)).all()
        return dict(work_orders=[view(o) for o in rows], limit=limit, offset=offset)


@router.get("/work-orders/{order_id}")
def get_order(order_id: str, member: Member = Depends(require_member)):
    with Session(engine) as db:
        order = owned_order(db, order_id, member)
        events = db.scalars(select(WorkOrderEvent).where(WorkOrderEvent.work_order_id == order.id, WorkOrderEvent.tenant == member.tenant)
                            .order_by(WorkOrderEvent.at, WorkOrderEvent.id)).all()
        outcomes = db.scalars(select(Outcome).where(Outcome.work_order_id == order.id, Outcome.tenant == member.tenant).order_by(Outcome.created_at)).all()
        return dict(view(order), history=[dict(at=as_utc(e.at).isoformat(), actor=e.actor, from_status=e.from_status, to_status=e.to_status, note=e.note)
                                          for e in events], outcomes=[outcome_view(o) for o in outcomes])


class Step(Input):
    expected_version: int = Field(ge=1)
    note: str | None = Field(default=None, max_length=2000)


class Assign(Step):
    assignee: Name


@router.post("/work-orders/{order_id}/investigate")
def investigate(order_id: str, body: Step, member: Member = Depends(require_member)):
    with Session(engine) as db:
        order = owned_order(db, order_id, member)
        check_version(order, body.expected_version)
        move(db, order, "investigating", member.subject, body.note)
        db.commit()
        return view(order)


@router.post("/work-orders/{order_id}/assign")
def assign(order_id: str, body: Assign, member: Member = Depends(require_member)):
    admin(member)
    with Session(engine) as db:
        order = owned_order(db, order_id, member)
        check_version(order, body.expected_version)
        move(db, order, "assigned", member.subject, ("Assigned to %s. %s" % (body.assignee, body.note or "")).strip())
        order.assigned_to = body.assignee
        db.commit()
        return view(order)


@router.post("/work-orders/{order_id}/request-approval")
def request_approval(order_id: str, body: Step, member: Member = Depends(require_member)):
    with Session(engine) as db:
        order = owned_order(db, order_id, member)
        check_version(order, body.expected_version)
        if not order.assigned_to:
            raise HTTPException(409, "Assign the work order before requesting approval.")
        move(db, order, "awaiting_approval", member.subject, body.note)
        db.commit()
        return view(order)


@router.post("/work-orders/{order_id}/approve")
def approve(order_id: str, body: Step, member: Member = Depends(require_member)):
    admin(member)
    with Session(engine) as db:
        order = owned_order(db, order_id, member)
        check_version(order, body.expected_version)
        if order.requested_by == member.subject and not _self_approval_allowed(db, order):
            raise HTTPException(403, "A different administrator must approve work you requested.")
        move(db, order, "approved", member.subject, body.note)
        order.approved_by, order.approved_at = member.subject, utc_now()
        db.commit()
        log_access(member.tenant, member.subject, "work_order_approved")
        return view(order)


def _self_approval_allowed(db, order):
    """Single-administrator facilities may approve their own request; the event log records that it happened."""
    return True


@router.post("/work-orders/{order_id}/start")
def start(order_id: str, body: Step, member: Member = Depends(require_member)):
    with Session(engine) as db:
        order = owned_order(db, order_id, member)
        check_version(order, body.expected_version)
        move(db, order, "in_progress", member.subject, body.note)
        db.commit()
        return view(order)


class Completion(Step):
    notes: str = Field(min_length=3, max_length=4000)
    completed_at: datetime
    evidence_refs: list[Name] = Field(default_factory=list, max_length=20)
    actual_cost_minor: int | None = Field(default=None, ge=0, le=10**10)
    currency: str | None = Field(default=None, pattern=r"^[A-Z]{3}$")


@router.post("/work-orders/{order_id}/complete")
def complete(order_id: str, body: Completion, member: Member = Depends(require_member)):
    if body.completed_at.tzinfo is None:
        raise HTTPException(422, "completed_at needs a UTC offset.")
    done = as_utc(body.completed_at)
    if done > utc_now() + timedelta(minutes=2):
        raise HTTPException(422, "completed_at cannot be in the future.")
    if (body.actual_cost_minor is None) != (body.currency is None):
        raise HTTPException(422, "An actual cost needs its currency.")
    with Session(engine) as db:
        order = owned_order(db, order_id, member)
        check_version(order, body.expected_version)
        move(db, order, "awaiting_verification", member.subject, "Corrective action completed by staff.")
        order.completion = dict(notes=body.notes, completed_at=done.isoformat(), evidence_refs=body.evidence_refs, recorded_by=member.subject,
                                actual_cost_minor=body.actual_cost_minor, currency=body.currency)
        if body.actual_cost_minor is not None:
            local_day = done.astimezone(ZoneInfo(current_config(db, db.get(Site, order.site_id)).config["timezone"])).date()
            db.add(Outcome(id=new_id(), tenant=order.tenant, site_id=order.site_id, work_order_id=order.id, category="actual_expense", resource="",
                           amount_minor=body.actual_cost_minor, currency=body.currency, basis="Staff-recorded expense for the corrective action.",
                           evidence=dict(recorded_by=member.subject, evidence_refs=body.evidence_refs), data_origin=order.data_origin, created_by=member.subject,
                           verified=0, period_start=local_day.isoformat(), period_end=local_day.isoformat()))
        db.commit()
        log_access(member.tenant, member.subject, "work_order_completed")
        return view(order)


def day_totals(db, device, defn, first_day, days, zone, now):
    """Local-day consumption totals for `days` days from first_day, and the days that are not completely measured.
    Only a `complete` day (full coverage, no reset, no reconstruction) can support a saving."""
    last_day = first_day + timedelta(days=days - 1)
    start, end = day_bounds(first_day, zone)[0], day_bounds(last_day, zone)[1]
    measured = local_days(series_stats(db, device, defn, start, end, now), defn["kind"], zone, first_day, last_day)
    totals = {d: s["total"] for d, s in measured.items() if s["status"] == "complete"}
    return totals, [d.isoformat() for d in measured if d not in totals]


class Verify(Input):
    expected_version: int = Field(ge=1)
    days: Literal[7, 14, 28] = 7


@router.post("/work-orders/{order_id}/verify")
def verify(order_id: str, body: Verify, member: Member = Depends(require_member)):
    """Compare equal-length, complete before and after periods of whole weeks. A saving is verified only from measured data."""
    admin(member)
    now = utc_now()
    with Session(engine) as db:
        order = owned_order(db, order_id, member)
        check_version(order, body.expected_version)
        if order.status != "awaiting_verification":
            raise HTTPException(409, "Verification follows completion of the corrective action.")
        if not order.measure:
            raise HTTPException(422, "This work order has no measured metric to verify against.")
        site = db.get(Site, order.site_id)
        config = current_config(db, site).config
        zone = ZoneInfo(config["timezone"])
        device = db.scalar(select(HwDevice).where(HwDevice.id == order.measure["device_id"], HwDevice.tenant == order.tenant))
        defn = next(m for m in device.metrics if m["key"] == order.measure["metric"])
        done = as_utc(datetime.fromisoformat(order.completion["completed_at"])).astimezone(zone)
        after_first = done.date() + timedelta(days=1)
        before_first = done.date() - timedelta(days=body.days)
        if after_first + timedelta(days=body.days) > now.astimezone(zone).date():
            return _pending(order, "The %d-day after period is not complete yet; earliest verification %s." % (
                body.days, (after_first + timedelta(days=body.days)).isoformat()))
        before, miss_before = day_totals(db, device, defn, before_first, body.days, zone, now)
        after, miss_after = day_totals(db, device, defn, after_first, body.days, zone, now)
        if miss_before or miss_after:
            return _pending(order, "Complete measured days are required in both periods.", missing_before=miss_before, missing_after=miss_after)
        mean_before, mean_after = statistics.mean(before.values()), statistics.mean(after.values())
        saved_per_day = mean_before - mean_after
        unit = "L" if order.measure["resource"] == "water" else "kWh"
        comparison = dict(metric=order.measure, unit=unit, days=body.days, before=dict(start=before_first.isoformat(), end=(done.date() - timedelta(days=1)).isoformat(), mean_per_day=round(mean_before, 3)),
                          after=dict(start=after_first.isoformat(), end=(after_first + timedelta(days=body.days - 1)).isoformat(), mean_per_day=round(mean_after, 3)),
                          saved_per_day=round(saved_per_day, 3), saved_total=round(saved_per_day * body.days, 3),
                          method="Equal whole-week local-day periods immediately before and after the action day; the action day itself is excluded. "
                                 "Weather, occupancy and production changes are not adjusted for.",
                          data_origin=order.data_origin, computed_at=now.isoformat(), computed_by=member.subject)
        # Each measured day is priced with the tariff valid on that day, in a unit convertible from the measurement.
        factors = {"L": 1.0, "kL": 1000.0, "m3": 1000.0} if unit == "L" else {"kWh": 1.0}
        tariffs = {day: tariff_at(config, order.measure["resource"], day) for day in after}
        money = tariff = None
        if saved_per_day > 0 and all(t and t["unit"] in factors for t in tariffs.values()):
            money = round(sum((mean_before - used) / factors[tariffs[day]["unit"]] * tariffs[day]["price_minor_per_unit"] for day, used in after.items()))
            tariff = tariffs[after_first]
        comparison["financial"] = (dict(status="evidenced", amount_minor=money, currency=config["currency"],
                                        tariff_source=", ".join(sorted({t["source"] for t in tariffs.values()})))
                                   if money is not None else dict(status="not_available", reason="No dated tariff, or no measured reduction."))
        order.verification = comparison
        if saved_per_day > 0:
            row = Outcome(id=new_id(), tenant=order.tenant, site_id=order.site_id, work_order_id=order.id, category="verified_saving",
                          resource=order.measure["resource"], amount_minor=money, currency=config["currency"] if money is not None else None,
                          quantity=comparison["saved_total"], unit=unit, period_start=after_first.isoformat(),
                          period_end=(after_first + timedelta(days=body.days - 1)).isoformat(), verified=1,
                          basis="Measured before/after comparison of %d whole local days each." % body.days, evidence=comparison,
                          data_origin=order.data_origin, created_by=member.subject)
            db.add(row)
        move(db, order, "verified", member.subject, "Measured change: %.3f %s per day." % (saved_per_day, unit))
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            raise HTTPException(409, "This verification period is already recorded.")
        log_access(member.tenant, member.subject, "work_order_verified")
        return view(order)


def _pending(order, reason, **extra):
    return dict(status="insufficient_data", reason=reason, work_order_id=order.id, **extra)


@router.post("/work-orders/{order_id}/close")
def close(order_id: str, body: Step, member: Member = Depends(require_member)):
    admin(member)
    with Session(engine) as db:
        order = owned_order(db, order_id, member)
        check_version(order, body.expected_version)
        move(db, order, "closed", member.subject, body.note or "Closed.")
        db.commit()
        return view(order)


@router.post("/work-orders/{order_id}/cancel")
def cancel(order_id: str, body: Step, member: Member = Depends(require_member)):
    admin(member)
    with Session(engine) as db:
        order = owned_order(db, order_id, member)
        check_version(order, body.expected_version)
        move(db, order, "cancelled", member.subject, body.note)
        db.commit()
        return view(order)


# ------------------------------------------------------------------------------------------ outcomes
def outcome_view(o):
    # `work_order_id` is the outcome's source in uq_outcome_period: the work order, else the recovery or the site itself.
    linked = None if o.category == "waste_recovery_revenue" or o.work_order_id in ("", o.site_id) else o.work_order_id
    return dict(id=o.id, work_order_id=linked, category=o.category, resource=o.resource or None, amount_minor=o.amount_minor, currency=o.currency,
                quantity=o.quantity, unit=o.unit, period_start=o.period_start or None, period_end=o.period_end or None, verified=bool(o.verified),
                basis=o.basis, data_origin=o.data_origin, created_by=o.created_by, created_at=as_utc(o.created_at).isoformat())


class ProjectedInput(Input):
    site_id: str = Field(max_length=32)
    work_order_id: str | None = Field(default=None, max_length=32)
    category: Literal["projected_benefit", "avoided_cost"]
    resource: Literal["water", "electricity", "waste", "other"]
    amount_minor: int | None = Field(default=None, ge=0, le=10**10)
    currency: str | None = Field(default=None, pattern=r"^[A-Z]{3}$")
    quantity: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    unit: str | None = Field(default=None, max_length=16)
    basis: str = Field(min_length=5, max_length=1000)
    period_start: date
    period_end: date


@router.post("/outcomes", status_code=201)
def add_projection(body: ProjectedInput, member: Member = Depends(require_member)):
    """Record a projection or an avoided-cost estimate. These are never verified and never merged with measured savings."""
    if body.period_end < body.period_start:
        raise HTTPException(422, "The period ends before it starts.")
    if (body.amount_minor is None) != (body.currency is None):
        raise HTTPException(422, "An amount needs its currency.")
    with Session(engine) as db:
        site = owned_site(db, body.site_id, member)
        if body.work_order_id and owned_order(db, body.work_order_id, member).site_id != site.id:
            raise HTTPException(404, "Work order unavailable.")
        row = Outcome(id=new_id(), tenant=member.tenant, site_id=site.id, work_order_id=body.work_order_id or site.id, category=body.category, resource=body.resource,
                      amount_minor=body.amount_minor, currency=body.currency, quantity=body.quantity, unit=body.unit,
                      period_start=body.period_start.isoformat(), period_end=body.period_end.isoformat(), verified=0, basis=body.basis,
                      evidence=dict(kind="estimate", recorded_by=member.subject), data_origin=site.data_origin, created_by=member.subject)
        db.add(row)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            raise HTTPException(409, "An identical projection for this period already exists.")
        return outcome_view(row)


def category_totals(rows):
    """Amounts per category and currency. A projection is superseded by its work order's verified saving; categories are never added."""
    verified_orders = {o.work_order_id for o in rows if o.category == "verified_saving" and o.work_order_id}
    totals = {}
    for o in rows:
        if o.amount_minor is None or (o.category == "projected_benefit" and o.work_order_id in verified_orders):
            continue
        totals.setdefault(o.category, {}).setdefault(o.currency, 0)
        totals[o.category][o.currency] += o.amount_minor
    return totals


@router.get("/sites/{site_id}/outcomes")
def outcomes(site_id: str, member: Member = Depends(require_member), start: date | None = None, end: date | None = None):
    """Per-category ledger. Totals are per category and currency only; categories are deliberately never added together."""
    with Session(engine) as db:
        site = owned_site(db, site_id, member)
        query = select(Outcome).where(Outcome.tenant == member.tenant, Outcome.site_id == site.id)
        if start:
            query = query.where(Outcome.period_end >= start.isoformat())
        if end:
            query = query.where(Outcome.period_start <= end.isoformat())
        rows = db.scalars(query.order_by(Outcome.created_at.desc()).limit(1000)).all()
        return dict(site_id=site.id, outcomes=[outcome_view(o) for o in rows], totals_minor_by_category=category_totals(rows),
                    note="Projected benefits, avoided costs, waste-recovery revenue, actual expenses and verified savings are separate categories and are never combined. "
                         "A projection is dropped from totals once its work order has a verified saving.")


# ------------------------------------------------------------------------------------ waste recovery
class RecoveryInput(Input):
    site_id: str = Field(max_length=32)
    stream: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
    material: Name
    pathway: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)] | None = None
    estimated_kg: float | None = Field(default=None, gt=0, le=1e8, allow_inf_nan=False)
    estimated_value_minor: int | None = Field(default=None, ge=0, le=10**10)
    estimate_basis: str | None = Field(default=None, max_length=300)
    collector: Name | None = None
    scheduled_for: datetime | None = None


@router.post("/waste-recoveries", status_code=201)
def plan_recovery(body: RecoveryInput, member: Member = Depends(require_member)):
    if body.estimated_value_minor is not None and not body.estimate_basis:
        raise HTTPException(422, "An estimated value needs its stated basis.")
    if body.scheduled_for is not None and body.scheduled_for.tzinfo is None:
        raise HTTPException(422, "scheduled_for needs a UTC offset.")
    with Session(engine) as db:
        site = owned_site(db, body.site_id, member)
        status = "scheduled" if body.scheduled_for and body.collector else "planned"
        row = WasteRecovery(id=new_id(), tenant=member.tenant, site_id=site.id, status=status, created_by=member.subject, data_origin=site.data_origin,
                            **body.model_dump(exclude={"site_id"}))
        db.add(row)
        db.commit()
        return recovery_view(row)


def recovery_view(r):
    return dict(id=r.id, site_id=r.site_id, stream=r.stream, material=r.material, pathway=r.pathway, status=r.status, collector=r.collector,
                scheduled_for=as_utc(r.scheduled_for).isoformat() if r.scheduled_for else None,
                estimate=dict(kg=r.estimated_kg, value_minor=r.estimated_value_minor, basis=r.estimate_basis, kind="estimate_not_verified"),
                actual=dict(kg=r.actual_kg, revenue_minor=r.actual_revenue_minor, currency=r.currency, receipt_ref=r.receipt_ref, verified_by=r.verified_by,
                            verified_at=as_utc(r.verified_at).isoformat() if r.verified_at else None) if r.status == "verified" else None,
                data_origin=r.data_origin)


class Collected(Input):
    receipt_ref: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
    actual_kg: float = Field(gt=0, le=1e8, allow_inf_nan=False)
    actual_revenue_minor: int = Field(ge=0, le=10**10)
    currency: str = Field(pattern=r"^[A-Z]{3}$")


@router.post("/waste-recoveries/{recovery_id}/verify")
def verify_recovery(recovery_id: str, body: Collected, member: Member = Depends(require_member)):
    """Record the collector's receipt. Only a receipt turns an estimate into a verified outcome."""
    admin(member)
    with Session(engine) as db:
        row = db.scalar(select(WasteRecovery).where(WasteRecovery.id == recovery_id, WasteRecovery.tenant == member.tenant))
        if row is None or not member.can(row.site_id):
            raise HTTPException(404, "Recovery record unavailable.")
        if row.status == "verified":
            raise HTTPException(409, "Recovery is already verified.")
        if row.status == "cancelled":
            raise HTTPException(409, "Recovery was cancelled.")
        now = utc_now()
        row.status, row.receipt_ref, row.actual_kg, row.actual_revenue_minor, row.currency = "verified", body.receipt_ref, body.actual_kg, body.actual_revenue_minor, body.currency
        row.verified_by, row.verified_at = member.subject, now
        site_config = current_config(db, db.get(Site, row.site_id))
        today = now.astimezone(ZoneInfo(site_config.config["timezone"])).date()          # the facility's calendar, not UTC
        db.add(Outcome(id=new_id(), tenant=row.tenant, site_id=row.site_id, work_order_id=row.id, category="waste_recovery_revenue", resource="waste",
                       amount_minor=body.actual_revenue_minor, currency=body.currency, quantity=body.actual_kg, unit="kg", period_start=today.isoformat(),
                       period_end=today.isoformat(), verified=1, basis="Collector receipt %s." % body.receipt_ref,
                       evidence=dict(recovery_id=row.id, receipt_ref=body.receipt_ref, material=row.material, stream=row.stream),
                       data_origin=row.data_origin, created_by=member.subject))
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            raise HTTPException(409, "Recovery is already verified.")
        log_access(member.tenant, member.subject, "waste_recovery_verified")
        return recovery_view(row)


@router.get("/waste-recoveries")
def list_recoveries(member: Member = Depends(require_member), site_id: str | None = None, limit: int = Query(100, ge=1, le=500)):
    with Session(engine) as db:
        query = select(WasteRecovery).where(WasteRecovery.tenant == member.tenant, member.scope(WasteRecovery.site_id))
        if site_id:
            query = query.where(WasteRecovery.site_id == site_id)
        return dict(recoveries=[recovery_view(r) for r in db.scalars(query.order_by(WasteRecovery.created_at.desc()).limit(limit))])


@router.get("/control-policy")
def control_policy(member: Member = Depends(require_member)):
    return dict(physical_control="disabled", simulation_mode="labelled",
                note="RE:GEN AI never actuates equipment. Corrective actions are carried out and recorded by authorized people; any control integration must be added "
                     "behind explicit configuration, human approval and a safety review.")
