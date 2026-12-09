"""Versioned, hardware-neutral HTTPS telemetry interface (/v1).

Devices are provisioned by an administrator, enrolled once with a single-use code, then authenticate with a
unique rotatable credential. Observations are stored as sent (canonical unit, explicit quality flags); counter
resets, rollovers, gaps and late arrivals are resolved when aggregating, never by rewriting history.
"""
import base64
import bisect
import csv
import hashlib
import hmac
import io
import json
import os
import secrets
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from typing import Annotated, Literal
from zoneinfo import ZoneInfo

import orjson
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import Response
from pydantic import AwareDatetime, Field, StringConstraints, model_validator
from sqlalchemy import (JSON, BigInteger, Boolean, CheckConstraint, Column, DateTime, Float, Index, Integer,
                        String, Text, UniqueConstraint, and_, cast, delete, func, or_, select)
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from core.auth import Member, expensive_member, require_member
from core.database import Base, engine, log_access
from core.facility import Asset, Site, Zone, current_config, is_open, owned_site, owned_zone, _fk
from core import ratelimit
from core.ratelimit import DEVICE_IP_LIMIT, limiter
from core.recovery import Input, Name, admin
from core.units import KINDS, QUANTITIES, canonical_unit, normalize

router = APIRouter(prefix="/v1", tags=["Hardware"])
API_VERSION = "1"
BUCKET = 900  # seconds; every IANA UTC offset is a multiple of 15 minutes, so local hours/days/months fold exactly
FUTURE_TOLERANCE = timedelta(minutes=2)
DRIFT_LIMIT_S = 300
MAX_BATCH = 500
ENROLLMENT_HOURS = 24
MAX_ENROLL_FAILURES = 5
Key = Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9_.-]{0,63}$")]
BigId = BigInteger().with_variant(Integer, "sqlite")


def utc_now():
    return datetime.now(timezone.utc)


def as_utc(value):
    if value is None:
        return None
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def _hash(secret):
    return hashlib.sha256(secret.encode()).hexdigest()


# ------------------------------------------------------------------------------ models
class HwDevice(Base):
    __tablename__ = "hw_devices"
    __table_args__ = (UniqueConstraint("tenant", "id"), _fk("site_id", target="facility_sites"),
                      _fk("zone_id", target="facility_zones"), _fk("asset_id", target="facility_assets"),
                      CheckConstraint("status in ('pending','active','revoked')", name="ck_hw_device_status"),
                      Index("ix_hw_device_site", "tenant", "site_id"))
    id = Column(String(32), primary_key=True)
    tenant = Column(String(128), nullable=False)
    site_id = Column(String(32), nullable=False)
    zone_id = Column(String(32))
    asset_id = Column(String(32))
    name = Column(String(160), nullable=False)
    status = Column(String(12), nullable=False, default="pending")
    simulated = Column(Boolean, nullable=False, default=False)
    metrics = Column(JSON, nullable=False)
    heartbeat_interval_s = Column(Integer, nullable=False, default=300)
    token_hash = Column(String(64))
    prev_token_hash = Column(String(64))
    prev_token_expires = Column(DateTime(timezone=True))
    enroll_hash = Column(String(64))
    enroll_expires = Column(DateTime(timezone=True))
    enroll_failures = Column(Integer, nullable=False, default=0)
    last_seen = Column(DateTime(timezone=True))
    last_heartbeat = Column(JSON)
    clock_drift_s = Column(Float)
    rollup_through = Column(JSON, nullable=False, default=dict)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utc_now)
    revoked_at = Column(DateTime(timezone=True))
    revoked_reason = Column(String(240))


class HwObservation(Base):
    __tablename__ = "hw_observations"
    __table_args__ = (UniqueConstraint("device_id", "metric", "observed_at"), _fk("device_id", target="hw_devices"),
                      Index("ix_hw_obs_tenant_time", "tenant", "observed_at"))
    id = Column(BigId, primary_key=True, autoincrement=True)
    tenant = Column(String(128), nullable=False)
    device_id = Column(String(32), nullable=False)
    metric = Column(String(64), nullable=False)
    observed_at = Column(DateTime(timezone=True), nullable=False)
    received_at = Column(DateTime(timezone=True), nullable=False)
    value = Column(Float, nullable=False)
    raw_value = Column(Float, nullable=False)
    raw_unit = Column(String(16), nullable=False)
    flags = Column(JSON, nullable=False, default=list)
    simulated = Column(Boolean, nullable=False, default=False)
    seq = Column(BigInteger)


class HwBatch(Base):
    __tablename__ = "hw_batches"
    __table_args__ = (_fk("device_id", target="hw_devices"),)
    device_id = Column(String(32), primary_key=True)
    batch_id = Column(String(64), primary_key=True)
    tenant = Column(String(128), nullable=False)
    digest = Column(String(64), nullable=False)
    summary = Column(JSON, nullable=False)
    received_at = Column(DateTime(timezone=True), nullable=False, default=utc_now)


class HwCalibration(Base):
    __tablename__ = "hw_calibrations"
    __table_args__ = (_fk("device_id", target="hw_devices"), CheckConstraint("status in ('pass','fail')", name="ck_hw_cal_status"),
                      Index("ix_hw_cal_device", "device_id", "performed_at"))
    id = Column(String(32), primary_key=True)
    tenant = Column(String(128), nullable=False)
    device_id = Column(String(32), nullable=False)
    metric = Column(String(64))
    performed_at = Column(DateTime(timezone=True), nullable=False)
    valid_until = Column(DateTime(timezone=True), nullable=False)
    status = Column(String(8), nullable=False)
    reference = Column(String(160), nullable=False)
    standard = Column(String(160))
    gain = Column(Float)
    offset = Column(Float)
    recorded_by = Column(String(128), nullable=False)


class HwRollup(Base):
    __tablename__ = "hw_rollups"
    __table_args__ = (_fk("device_id", target="hw_devices"),)
    device_id = Column(String(32), primary_key=True)
    metric = Column(String(64), primary_key=True)
    bucket = Column(DateTime(timezone=True), primary_key=True)
    tenant = Column(String(128), nullable=False, index=True)
    stats = Column(JSON, nullable=False)


# -------------------------------------------------------------------------- definitions
class MetricDef(Input):
    key: Key
    quantity: Literal[tuple(QUANTITIES) + ("custom",)]
    kind: Literal[KINDS]
    custom_unit: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=16)] | None = None   # readings carry it
    custom_min: float | None = Field(default=None, allow_inf_nan=False)
    custom_max: float | None = Field(default=None, allow_inf_nan=False)
    expected_interval_s: int | None = Field(default=None, ge=1, le=86400)
    counter_max: float | None = Field(default=None, gt=0, allow_inf_nan=False)
    max_hold_s: int | None = Field(default=None, ge=1, le=86400)
    # Optional context for analysis: meter hierarchy (parent = "<device_id>:<metric>"), supply source, equipment role, grouping.
    role: Name | None = None
    source: Name | None = None
    group: Name | None = None
    parent: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{1,32}:[a-z0-9][a-z0-9_.-]{0,63}$")] | None = None

    @model_validator(mode="after")
    def coherent(self):
        if self.quantity == "custom":
            if not (self.custom_unit and self.custom_min is not None and self.custom_max is not None and self.custom_min < self.custom_max):
                raise ValueError("Custom metrics need a unit and explicit minimum and maximum.")
            if self.kind == "state":
                raise ValueError("Use equipment_state for state metrics.")
        else:
            if self.kind not in QUANTITIES[self.quantity].kinds:
                raise ValueError("Measurement kind is not valid for this quantity.")
            if self.custom_unit or self.custom_min is not None or self.custom_max is not None:
                raise ValueError("Custom bounds apply only to custom metrics.")
        if self.counter_max is not None and self.kind != "counter":
            raise ValueError("counter_max applies to counters only.")
        return self


def bounds(defn):
    if defn["quantity"] == "custom":
        return defn["custom_min"], defn["custom_max"]
    spec = QUANTITIES[defn["quantity"]]
    return spec.low, spec.high


class DeviceInput(Input):
    name: Name
    site_id: str = Field(max_length=32)
    zone_id: str | None = Field(default=None, max_length=32)
    asset_id: str | None = Field(default=None, max_length=32)
    metrics: list[MetricDef] = Field(min_length=1, max_length=50)
    heartbeat_interval_s: int = Field(default=300, ge=10, le=86400)
    simulated: bool = False

    @model_validator(mode="after")
    def unique_keys(self):
        if len({m.key for m in self.metrics}) != len(self.metrics):
            raise ValueError("Duplicate metric keys.")
        return self


def owned_device(db, device_id, member):
    device = db.scalar(select(HwDevice).where(HwDevice.id == device_id, HwDevice.tenant == member.tenant))
    if device is None or not member.can(device.site_id):
        raise HTTPException(404, "Device unavailable.")
    return device


def _issue_enrollment(device):
    code = secrets.token_urlsafe(24)
    device.enroll_hash = _hash(code)
    device.enroll_expires = utc_now() + timedelta(hours=ENROLLMENT_HOURS)
    device.enroll_failures = 0
    return code


def _device_view(d):
    return dict(id=d.id, name=d.name, site_id=d.site_id, zone_id=d.zone_id, asset_id=d.asset_id, status=d.status,
                simulated=d.simulated, data_origin="simulated" if d.simulated else "real", metrics=d.metrics)


@router.get("/interface")
def interface_contract():
    """Public description of the ingestion contract and supported quantities."""
    return dict(version=API_VERSION, max_batch=MAX_BATCH, bucket_seconds=BUCKET,
                quantities={k: dict(canonical_unit=v.canonical, units=sorted(v.units), kinds=v.kinds) for k, v in QUANTITIES.items()},
                custom="Declare quantity 'custom' with custom_unit, custom_min and custom_max.",
                statuses=["accepted", "duplicate", "conflict", "rejected"], flags=FLAGS)


FLAGS = ["late", "clock_drift", "uncalibrated", "calibration_expired", "calibration_failed", "counter_reset", "rollover",
         "conflicting_resend", "simulated"]


@router.post("/devices", status_code=201)
def create_device(body: DeviceInput, member: Member = Depends(require_member)):
    admin(member)
    if body.simulated and os.getenv("REGEN_ENV") == "production" and os.getenv("REGEN_ALLOW_SIMULATION") != "1":
        raise HTTPException(403, "Simulated devices are disabled in production.")
    with Session(engine) as db:
        site = owned_site(db, body.site_id, member)
        if body.simulated != (site.data_origin == "simulated"):
            raise HTTPException(422, "Simulated devices belong only to simulated sites, and real devices only to real sites.")
        if body.zone_id:
            owned_zone(db, body.zone_id, member, site.id)
        if body.asset_id:
            asset = db.scalar(select(Asset).where(Asset.id == body.asset_id, Asset.tenant == member.tenant, Asset.site_id == site.id))
            if asset is None:
                raise HTTPException(404, "Asset unavailable.")
        device = HwDevice(id=secrets.token_hex(16), tenant=member.tenant, site_id=site.id, zone_id=body.zone_id, asset_id=body.asset_id,
                          name=body.name, status="pending", simulated=body.simulated,
                          metrics=[m.model_dump(mode="json") for m in body.metrics], heartbeat_interval_s=body.heartbeat_interval_s)
        code = _issue_enrollment(device)
        db.add(device)
        db.commit()
        log_access(member.tenant, member.subject, "device_created")
        return dict(_device_view(device), enrollment_code=code, enrollment_expires=as_utc(device.enroll_expires).isoformat(),
                    note="The enrollment code is shown once and works once.")


@router.post("/devices/{device_id}/enrollment")
def reissue_enrollment(device_id: str, member: Member = Depends(require_member)):
    admin(member)
    with Session(engine) as db:
        device = owned_device(db, device_id, member)
        if device.status != "pending":
            raise HTTPException(409, "Only pending devices can be re-enrolled; rotate the credential instead.")
        code = _issue_enrollment(device)
        db.commit()
        return dict(enrollment_code=code, enrollment_expires=as_utc(device.enroll_expires).isoformat())


class Provision(Input):
    device_id: str = Field(max_length=32)
    enrollment_code: str = Field(min_length=16, max_length=128)
    firmware: str | None = Field(default=None, max_length=64)


@router.post("/provision")
def provision(body: Provision):
    """Exchange a single-use enrollment code for the device credential. Failures are counted and lock the code."""
    with Session(engine) as db:
        device = db.get(HwDevice, body.device_id)
        denied = HTTPException(401, "Enrollment refused.")
        if device is None or device.status != "pending" or not device.enroll_hash:
            raise denied
        if device.enroll_failures >= MAX_ENROLL_FAILURES or as_utc(device.enroll_expires) < utc_now():
            raise denied
        if not hmac.compare_digest(device.enroll_hash, _hash(body.enrollment_code)):
            device.enroll_failures += 1
            db.commit()
            raise denied
        secret = secrets.token_urlsafe(32)
        device.token_hash, device.enroll_hash, device.enroll_expires, device.status = _hash(secret), None, None, "active"
        device.last_heartbeat = {"firmware": body.firmware} if body.firmware else None
        tenant, identifier, interval, metrics = device.tenant, device.id, device.heartbeat_interval_s, device.metrics
        db.commit()
    log_access(tenant, "device:" + identifier, "device_provisioned")
    return dict(device_id=identifier, device_token="rgd_%s.%s" % (identifier, secret), api_version=API_VERSION,
                heartbeat_interval_s=interval, metrics=metrics)


class Rotate(Input):
    grace_seconds: int = Field(default=0, ge=0, le=3600)


@router.post("/devices/{device_id}/rotate")
def rotate_credential(device_id: str, body: Rotate, member: Member = Depends(require_member)):
    admin(member)
    with Session(engine) as db:
        device = owned_device(db, device_id, member)
        if device.status != "active":
            raise HTTPException(409, "Only active devices have a credential to rotate.")
        secret = secrets.token_urlsafe(32)
        device.prev_token_hash = device.token_hash if body.grace_seconds else None
        device.prev_token_expires = utc_now() + timedelta(seconds=body.grace_seconds) if body.grace_seconds else None
        device.token_hash = _hash(secret)
        db.commit()
        log_access(member.tenant, member.subject, "device_rotated")
        return dict(device_token="rgd_%s.%s" % (device.id, secret), previous_valid_seconds=body.grace_seconds)


class Revoke(Input):
    reason: Name


@router.post("/devices/{device_id}/revoke")
def revoke_device(device_id: str, body: Revoke, member: Member = Depends(require_member)):
    admin(member)
    with Session(engine) as db:
        device = owned_device(db, device_id, member)
        device.status, device.revoked_at, device.revoked_reason = "revoked", utc_now(), body.reason
        device.token_hash = device.prev_token_hash = device.enroll_hash = None
        db.commit()
        log_access(member.tenant, member.subject, "device_revoked")
        return {"status": "revoked"}


@router.get("/devices")
def list_devices(member: Member = Depends(require_member), site_id: str | None = None, limit: int = Query(200, ge=1, le=500),
                 offset: int = Query(0, ge=0), include_health: bool = False):
    with Session(engine) as db:
        stmt = select(HwDevice).where(HwDevice.tenant == member.tenant, member.scope(HwDevice.site_id))
        if site_id:
            stmt = stmt.where(HwDevice.site_id == site_id)
        devices = db.scalars(stmt.order_by(HwDevice.name, HwDevice.id).offset(offset).limit(limit)).all()
        if not include_health:
            return [_device_view(d) for d in devices]
        # One request for a page of devices and their health, instead of one request per device.
        now = utc_now()
        newest = latest_many(db, member.tenant, [(d, m) for d in devices for m in d.metrics], now + FUTURE_TOLERANCE)
        calibrations = defaultdict(list)
        for row in db.scalars(select(HwCalibration).where(HwCalibration.tenant == member.tenant, HwCalibration.device_id.in_([d.id for d in devices]))):
            calibrations[row.device_id].append(row)
        return [dict(_device_view(d), health=device_health(db, d, now, {m["key"]: newest.get((d.id, m["key"]), (None, None))[1] for m in d.metrics},
                                                           calibrations[d.id])) for d in devices]


# ------------------------------------------------------------------- device authentication
def rate_limit(device_id, observations):
    """Per-device request and observation allowance per minute, shared by every API process."""
    ratelimit.shared_hit("device", device_id, ratelimit.allowance("REGEN_DEVICE_REQUESTS_PER_MIN", 120))
    if observations:
        ratelimit.shared_hit("device-observations", device_id, ratelimit.allowance("REGEN_DEVICE_OBSERVATIONS_PER_MIN", 6000), observations)


def device_session(device_id, request, observations=0):
    """Authenticate the device credential against the path id. All failures look identical."""
    scheme, _, token = request.headers.get("Authorization", "").partition(" ")
    denied = HTTPException(401, "Device authentication required.", headers={"WWW-Authenticate": "Bearer"})
    prefix = "rgd_%s." % device_id
    db = Session(engine)
    try:
        device = db.get(HwDevice, device_id) if scheme.lower() == "bearer" and token.startswith(prefix) and len(token) < 200 else None
        digest = _hash(token[len(prefix):])
        ok = bool(device and device.status == "active" and (
            (device.token_hash and hmac.compare_digest(device.token_hash, digest)) or
            (device.prev_token_hash and device.prev_token_expires and as_utc(device.prev_token_expires) > utc_now()
             and hmac.compare_digest(device.prev_token_hash, digest))))
        db.rollback()                      # end the read transaction before the limiter writes on its own connection
        if not ok:
            if ratelimit.enforced():          # repeated bad credentials from one address are limited like anonymous traffic
                ratelimit.shared_hit("anon", ratelimit.client_ip(request), ratelimit.allowance("REGEN_ANON_REQUESTS_PER_MIN", 120))
            raise denied
        rate_limit(device_id, observations)
        return db, device
    except BaseException:
        db.close()
        raise


# ----------------------------------------------------------------------- ingestion logic
class Observation(Input):
    metric: Key
    observed_at: AwareDatetime
    value: float | bool = Field(allow_inf_nan=False)
    unit: str = Field(min_length=1, max_length=16)
    seq: int | None = Field(default=None, ge=0, le=2**62)


class Batch(Input):
    batch_id: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_.:-]{8,64}$")]
    sent_at: AwareDatetime
    observations: list[Observation] = Field(min_length=1, max_length=MAX_BATCH)


def counter_step(previous, current, counter_max=None):
    """Increase of a cumulative counter between two readings, with its quality flag (None when ordinary)."""
    if current >= previous:
        return current - previous, None
    if counter_max and previous >= 0.9 * counter_max and current <= 0.1 * counter_max:
        return counter_max - previous + current, "rollover"
    return current, "counter_reset"


def bucket_of(moment):
    return datetime.fromtimestamp(int(as_utc(moment).timestamp()) // BUCKET * BUCKET, timezone.utc)


def _calibration_flags(calibrations, metric, at):
    relevant = [c for c in calibrations if c.metric in (None, metric) and as_utc(c.performed_at) <= at]
    if not relevant:
        return "uncalibrated"
    latest = max(relevant, key=lambda c: as_utc(c.performed_at))
    if latest.status == "fail":
        return "calibration_failed"
    return "calibration_expired" if as_utc(latest.valid_until) < at else None


def _invalidate(db, device, metric, earliest, latest_at, max_age):
    """Readings at or behind the rollup watermark change cached buckets from the preceding reading to the following one:
    drop those rollups and rewind the watermark so they are recomputed from raw evidence. Caller holds the device row lock."""
    through = dict(device.rollup_through or {})
    if metric not in through:
        return
    base = [HwObservation.device_id == device.id, HwObservation.metric == metric]
    before = db.scalar(select(HwObservation.observed_at).where(*base, HwObservation.observed_at < earliest)
                       .order_by(HwObservation.observed_at.desc()).limit(1))
    after = db.scalar(select(HwObservation.observed_at).where(*base, HwObservation.observed_at > latest_at)
                      .order_by(HwObservation.observed_at).limit(1))
    low = bucket_of(as_utc(before or earliest) - TICK)
    low = max(low, bucket_of(utc_now() - max_age))       # never discard rollups whose raw evidence retention already removed
    condition = [HwRollup.device_id == device.id, HwRollup.metric == metric, HwRollup.bucket >= low]
    if after is not None:
        condition.append(HwRollup.bucket <= bucket_of(as_utc(after)))
    db.execute(delete(HwRollup).where(*condition))
    if datetime.fromisoformat(through[metric]) > low:
        through[metric] = low.isoformat()
        device.rollup_through = through


def _insert_new(db, rows):
    """Bulk insert that ignores a (device, metric, time) already present."""
    if db.get_bind().dialect.name == "postgresql":
        from sqlalchemy.dialects.postgresql import insert
    else:
        from sqlalchemy.dialects.sqlite import insert
    for part in _chunks(rows, 200):
        db.execute(insert(HwObservation).values(part).on_conflict_do_nothing(index_elements=["device_id", "metric", "observed_at"]))


def ingest_batch(db, device, batch, now=None):
    now = now or utc_now()
    defs = {m["key"]: m for m in device.metrics}
    config = current_config(db, db.get(Site, device.site_id))
    max_age = timedelta(days=config.config["policies"]["raw_retention_days"] if config else 90)
    drift = (as_utc(batch.sent_at) - now).total_seconds()
    drifting = abs(drift) > DRIFT_LIMIT_S
    calibrations = db.scalars(select(HwCalibration).where(HwCalibration.device_id == device.id, HwCalibration.tenant == device.tenant)).all()
    results, tally = [None] * len(batch.observations), dict(accepted=0, duplicate=0, conflict=0, rejected=0)

    def verdict(index, status, reason=None, flags=None):
        tally[status] += 1
        results[index] = {k: v for k, v in dict(index=index, status=status, reason=reason, flags=flags).items() if v is not None}

    valid = []
    for index, obs in enumerate(batch.observations):
        defn = defs.get(obs.metric)
        at = as_utc(obs.observed_at)
        if defn is None:
            verdict(index, "rejected", "unknown_metric")
            continue
        if at > now + FUTURE_TOLERANCE:
            verdict(index, "rejected", "future_timestamp")
            continue
        if at < now - max_age:
            verdict(index, "rejected", "timestamp_too_old")
            continue
        try:
            if defn["kind"] == "state":
                if obs.unit != "state" or float(obs.value) not in (0.0, 1.0):
                    raise ValueError()
                canonical = float(obs.value)
            else:
                if isinstance(obs.value, bool):
                    raise ValueError()
                canonical = normalize(defn["quantity"], obs.unit, obs.value, defn.get("custom_unit"))
        except ValueError:
            verdict(index, "rejected", "unsupported_unit_or_value")
            continue
        low, high = bounds(defn)
        if not low <= canonical <= high or (defn.get("counter_max") and canonical > defn["counter_max"]):
            verdict(index, "rejected", "out_of_range")
            continue
        valid.append((index, obs, defn, at, canonical))

    # One look-up and one bulk insert per metric, not one round trip per observation.
    for name in sorted({v[1].metric for v in valid}):
        mine = [v for v in valid if v[1].metric == name]
        defn = mine[0][2]
        low_at, high_at = min(v[3] for v in mine), max(v[3] for v in mine)
        base = [HwObservation.device_id == device.id, HwObservation.metric == name]
        stored = {as_utc(r.observed_at): r for r in db.scalars(select(HwObservation).where(
            *base, HwObservation.observed_at >= low_at, HwObservation.observed_at <= high_at))}
        newest = db.scalar(select(HwObservation.observed_at).where(*base).order_by(HwObservation.observed_at.desc()).limit(1))
        newest = as_utc(newest) if newest else None
        series = {at: r.value for at, r in stored.items()}
        if defn["kind"] == "counter":
            row = db.execute(select(HwObservation.value, HwObservation.observed_at).where(*base, HwObservation.observed_at < low_at)
                             .order_by(HwObservation.observed_at.desc()).limit(1)).first()
            if row:
                series[as_utc(row[1])] = row[0]
        order, fresh, conflicted = sorted(series), {}, False
        for index, obs, _, at, canonical in mine:
            existing = series.get(at)
            if existing is not None:
                if abs(existing - canonical) <= 1e-9 * max(1.0, abs(canonical)):
                    verdict(index, "duplicate")
                    continue
                kept = fresh.get(at)
                if kept is not None and "conflicting_resend" not in kept["flags"]:
                    kept["flags"].append("conflicting_resend")
                elif at in stored and "conflicting_resend" not in stored[at].flags:
                    stored[at].flags = [*stored[at].flags, "conflicting_resend"]
                    conflicted = True
                verdict(index, "conflict", "different_value_for_existing_timestamp")
                continue
            flags = []
            if device.simulated:
                flags.append("simulated")
            if drifting:
                flags.append("clock_drift")
            if newest is not None and at < newest:
                flags.append("late")
            calibration = _calibration_flags(calibrations, name, at)
            if calibration:
                flags.append(calibration)
            if defn["kind"] == "counter":
                position = bisect.bisect_left(order, at)
                if position:
                    flag = counter_step(series[order[position - 1]], canonical, defn.get("counter_max"))[1]
                    if flag:
                        flags.append(flag)
            bisect.insort(order, at)
            series[at] = canonical
            newest = max(at, newest) if newest else at
            fresh[at] = dict(tenant=device.tenant, device_id=device.id, metric=name, observed_at=at, received_at=now, value=canonical,
                             raw_value=float(obs.value), raw_unit=obs.unit, flags=flags, simulated=device.simulated, seq=obs.seq)
            verdict(index, "accepted", flags=flags or None)
        db.flush()
        if fresh:
            _insert_new(db, list(fresh.values()))
        changed = list(fresh) + ([at for at, r in stored.items() if "conflicting_resend" in r.flags] if conflicted else [])
        mark = (device.rollup_through or {}).get(name)
        if changed and mark and min(changed) < datetime.fromisoformat(mark) + timedelta(seconds=hold_seconds(defn)):
            _invalidate(db, device, name, min(changed), max(changed), max_age)
    device.last_seen = now
    device.clock_drift_s = drift
    return dict(batch_id=batch.batch_id, replayed=False, server_time=now.isoformat(), clock_drift_seconds=round(drift, 3), **tally, results=results)


@router.post("/devices/{device_id}/telemetry")
@limiter.limit(DEVICE_IP_LIMIT)
def telemetry(device_id: str, batch: Batch, request: Request):
    db, device = device_session(device_id, request, len(batch.observations))
    with db:
        # Serialises batches of one device with each other and with rollup maintenance.
        db.refresh(device, with_for_update=True)
        digest = _hash(json.dumps([o.model_dump(mode="json") for o in batch.observations], sort_keys=True))
        stored = db.get(HwBatch, (device.id, batch.batch_id))
        if stored is not None:
            if stored.digest != digest:
                raise HTTPException(409, "batch_id was already used with different content.")
            return dict(stored.summary, replayed=True)
        summary = ingest_batch(db, device, batch)
        db.add(HwBatch(device_id=device.id, batch_id=batch.batch_id, tenant=device.tenant, digest=digest,
                       summary={k: v for k, v in summary.items() if k != "replayed"}))
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            stored = db.get(HwBatch, (device.id, batch.batch_id))
            if stored is None or stored.digest != digest:
                raise HTTPException(409, "batch_id was already used with different content.")
            return dict(stored.summary, replayed=True)
        return summary


class Heartbeat(Input):
    sent_at: AwareDatetime
    firmware: str | None = Field(default=None, max_length=64)
    uptime_s: int | None = Field(default=None, ge=0)
    backlog: int | None = Field(default=None, ge=0, le=10**9)


@router.post("/devices/{device_id}/heartbeat")
@limiter.limit(DEVICE_IP_LIMIT)
def heartbeat(device_id: str, body: Heartbeat, request: Request):
    db, device = device_session(device_id, request)
    with db:
        now = utc_now()
        device.last_seen = now
        device.clock_drift_s = (as_utc(body.sent_at) - now).total_seconds()
        device.last_heartbeat = body.model_dump(mode="json")
        db.commit()
        return dict(server_time=now.isoformat(), clock_drift_seconds=round(device.clock_drift_s, 3),
                    clock_ok=abs(device.clock_drift_s) <= DRIFT_LIMIT_S)


# ------------------------------------------------------------------------ calibration
class CalibrationInput(Input):
    metric: Key | None = None
    performed_at: AwareDatetime
    valid_until: AwareDatetime
    status: Literal["pass", "fail"]
    reference: Name
    standard: Name | None = None
    gain: float | None = Field(default=None, allow_inf_nan=False)
    offset: float | None = Field(default=None, allow_inf_nan=False)


@router.post("/devices/{device_id}/calibrations", status_code=201)
def add_calibration(device_id: str, body: CalibrationInput, member: Member = Depends(require_member)):
    """Records calibration evidence. Gain and offset are informational; raw readings are never rewritten."""
    admin(member)
    with Session(engine) as db:
        device = owned_device(db, device_id, member)
        if body.metric and body.metric not in {m["key"] for m in device.metrics}:
            raise HTTPException(422, "Unknown metric for this device.")
        if body.valid_until <= body.performed_at or body.performed_at > utc_now():
            raise HTTPException(422, "Calibration must be performed in the past and expire after it was performed.")
        row = HwCalibration(id=secrets.token_hex(16), tenant=member.tenant, device_id=device.id, metric=body.metric,
                            performed_at=as_utc(body.performed_at), valid_until=as_utc(body.valid_until), status=body.status,
                            reference=body.reference, standard=body.standard, gain=body.gain, offset=body.offset, recorded_by=member.subject)
        db.add(row)
        db.commit()
        return {"id": row.id}


@router.get("/devices/{device_id}/calibrations")
def list_calibrations(device_id: str, member: Member = Depends(require_member)):
    with Session(engine) as db:
        device = owned_device(db, device_id, member)
        rows = db.scalars(select(HwCalibration).where(HwCalibration.device_id == device.id, HwCalibration.tenant == member.tenant)
                          .order_by(HwCalibration.performed_at.desc()).limit(200))
        return [dict(id=r.id, metric=r.metric, performed_at=as_utc(r.performed_at).isoformat(), valid_until=as_utc(r.valid_until).isoformat(),
                     status=r.status, reference=r.reference, standard=r.standard, gain=r.gain, offset=r.offset) for r in rows]


# ----------------------------------------------------------------------------- health
def device_health(db, device, now=None, last=None, calibrations=None):
    now = now or utc_now()
    seen = as_utc(device.last_seen)
    if device.status != "active":
        status = device.status
    elif seen is None:
        status = "never_seen"
    else:
        age = (now - seen).total_seconds()
        status = "online" if age <= 2 * device.heartbeat_interval_s else "stale" if age <= 5 * device.heartbeat_interval_s else "offline"
    if last is None:
        last = {}
        for m in device.metrics:               # one index probe per metric; never a scan of the device's history
            last[m["key"]] = db.scalar(select(HwObservation.observed_at).where(HwObservation.device_id == device.id, HwObservation.metric == m["key"])
                                       .order_by(HwObservation.observed_at.desc()).limit(1))
    if calibrations is None:
        calibrations = db.scalars(select(HwCalibration).where(HwCalibration.device_id == device.id)).all()
    metrics = []
    for m in device.metrics:
        seen_at = as_utc(last.get(m["key"]))
        interval = m.get("expected_interval_s")
        stale = None if not interval else (seen_at is None or (now - seen_at).total_seconds() > 2 * interval)
        metrics.append(dict(key=m["key"], last_observed_at=seen_at.isoformat() if seen_at else None, stale=stale,
                            calibration=_calibration_flags(calibrations, m["key"], now) or "valid"))
    return dict(device_id=device.id, status=status, last_seen=seen.isoformat() if seen else None, clock_drift_seconds=device.clock_drift_s,
                heartbeat=device.last_heartbeat, data_origin="simulated" if device.simulated else "real", metrics=metrics)


@router.get("/devices/{device_id}/health")
def health(device_id: str, member: Member = Depends(require_member)):
    with Session(engine) as db:
        return device_health(db, owned_device(db, device_id, member))


# --------------------------------------------------------------------- range queries
def _cursor(row):
    return base64.urlsafe_b64encode(("%s|%s" % (as_utc(row.observed_at).isoformat(), row.id)).encode()).decode()


def _parse_cursor(value):
    try:
        stamp, ident = base64.urlsafe_b64decode(value.encode()).decode().split("|")
        return datetime.fromisoformat(stamp), int(ident)
    except (ValueError, UnicodeDecodeError):
        raise HTTPException(422, "Invalid cursor.")


def _range(start, end, default_days=1, maximum_days=366, include_tolerated_future=False):
    # Raw-reading queries default to "now plus the accepted clock tolerance": a reading stamped up to FUTURE_TOLERANCE ahead is accepted, so it must be visible.
    end = as_utc(end) if end else utc_now() + (FUTURE_TOLERANCE if include_tolerated_future else timedelta(0))
    start = as_utc(start) if start else end - timedelta(days=default_days)
    if start >= end or end - start > timedelta(days=maximum_days):
        raise HTTPException(422, "Provide a valid range of at most %d days." % maximum_days)
    return start, end


def _metric(device, key):
    defn = next((m for m in device.metrics if m["key"] == key), None)
    if defn is None:
        raise HTTPException(404, "Metric unavailable.")
    return defn


def _obs_view(r):
    return dict(metric=r.metric, observed_at=as_utc(r.observed_at).isoformat(), received_at=as_utc(r.received_at).isoformat(), value=r.value,
                raw_value=r.raw_value, raw_unit=r.raw_unit, flags=r.flags, data_origin="simulated" if r.simulated else "real")


def _page(db, device, metric, start, end, limit, cursor):
    stmt = select(HwObservation).where(HwObservation.device_id == device.id, HwObservation.tenant == device.tenant,
                                       HwObservation.metric == metric, HwObservation.observed_at >= start, HwObservation.observed_at < end)
    if cursor:
        at, ident = _parse_cursor(cursor)
        stmt = stmt.where(or_(HwObservation.observed_at > at, and_(HwObservation.observed_at == at, HwObservation.id > ident)))
    rows = db.scalars(stmt.order_by(HwObservation.observed_at, HwObservation.id).limit(limit + 1)).all()
    return rows[:limit], (_cursor(rows[limit - 1]) if len(rows) > limit else None)


@router.get("/devices/{device_id}/observations")
def query_observations(device_id: str, metric: str, member: Member = Depends(require_member), start: datetime | None = None,
                       end: datetime | None = None, limit: int = Query(1000, ge=1, le=5000), cursor: str | None = None):
    start, end = _range(start, end, include_tolerated_future=True)
    with Session(engine) as db:
        device = owned_device(db, device_id, member)
        defn = _metric(device, metric)
        rows, nxt = _page(db, device, metric, start, end, limit, cursor)
        return dict(device_id=device.id, metric=metric, unit=canonical_unit(defn["quantity"], defn.get("custom_unit")),
                    kind=defn["kind"], observations=[_obs_view(r) for r in rows], next_cursor=nxt)


def _cell(text):
    """Configured free text must not be read as a formula by a spreadsheet."""
    return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


@router.get("/devices/{device_id}/export.csv")
def export_csv(device_id: str, metric: str, start: datetime, end: datetime, member: Member = Depends(expensive_member)):
    start, end = _range(start, end, include_tolerated_future=True)
    out, cursor, written = io.StringIO(), None, 0
    writer = csv.writer(out)
    writer.writerow(["observed_at", "metric", "value", "unit", "raw_value", "raw_unit", "flags", "data_origin"])
    with Session(engine) as db:
        device = owned_device(db, device_id, member)
        defn = _metric(device, metric)
        unit = canonical_unit(defn["quantity"], defn.get("custom_unit"))
        while written < 100000:
            rows, cursor = _page(db, device, metric, start, end, 5000, cursor)
            for r in rows:
                v = _obs_view(r)
                writer.writerow([v["observed_at"], metric, r.value, _cell(unit), r.raw_value, _cell(r.raw_unit), " ".join(r.flags), v["data_origin"]])
            written += len(rows)
            if not cursor:
                break
    log_access(member.tenant, member.subject, "telemetry_exported")
    return Response(out.getvalue(), media_type="text/csv", headers={"Content-Disposition": "attachment; filename=observations.csv"})


# ------------------------------------------------------------------------- aggregation
# Consumption (counter and interval readings) is attributed to the time that *ends* at the reading's timestamp, so a reading stamped
# exactly at a period boundary closes the earlier period. Each bucket also records how many seconds are evidenced by readings
# (`cov_s`) and how much counter consumption accumulated across an unmeasured gap (`gap_delta`). Totals are never filled in.
COMPLETE_COVERAGE = 0.98
ESTIMATE_FLAGS = ("rollover", "clock_drift", "conflicting_resend", "coverage_unknown")
TICK = timedelta(microseconds=1)


def hold_seconds(defn):
    """Longest spacing between two readings that still counts as continuous measurement."""
    expected = defn.get("expected_interval_s")
    return defn.get("max_hold_s") or (2 * expected if expected else 3600)


def _empty():
    return dict(n=0, sum=0.0, min=None, max=None, delta=0.0, on_s=0.0, obs_s=0.0, resets=0, flags=[], cov_s=0.0, gap_delta=0.0)


def _merge(a, b):
    for key in ("n", "sum", "delta", "on_s", "obs_s", "resets"):
        a[key] += b[key]
    legacy = "cov_s" not in b               # a rollup written before coverage was recorded: unknown, never assumed complete
    a["cov_s"] += b.get("cov_s", 0.0)
    a["gap_delta"] += b.get("gap_delta", 0.0)
    low, high = b["min"], b["max"]
    if low is not None and (a["min"] is None or low < a["min"]):
        a["min"] = low
    if high is not None and (a["max"] is None or high > a["max"]):
        a["max"] = high
    if legacy or (b["flags"] and b["flags"] != a["flags"]):
        a["flags"] = sorted(set(a["flags"]) | set(b["flags"]) | ({"coverage_unknown"} if legacy else set()))
    return a


def _spread(out, since, until, start, end, field="cov_s"):
    """Add the seconds of [since, until) that fall inside [start, end) to each 15-minute bucket."""
    cursor, until = max(since, start), min(until, end)
    while cursor < until:
        edge = min(until, bucket_of(cursor) + timedelta(seconds=BUCKET))
        out[bucket_of(cursor)][field] += (edge - cursor).total_seconds()
        cursor = edge


def compute_buckets(defn, previous, rows, start, end, now):
    """Fifteen-minute statistics from time-ordered rows (value, observed_at, flags). `previous` is the preceding row; rows at or
    after `end` may be included so that coverage up to `end` is known."""
    out = defaultdict(_empty)
    kind, expected, hold = defn["kind"], defn.get("expected_interval_s"), hold_seconds(defn)
    flagged = ("late", "clock_drift", "uncalibrated", "calibration_expired", "calibration_failed", "conflicting_resend", "simulated")
    sequence = ([(previous[0], previous[1], [])] if previous is not None and kind == "state" else []) + [tuple(r) for r in rows]
    last = previous
    consumption = kind in ("counter", "interval")
    for i, (value, at, flags) in enumerate(sequence):
        at = as_utc(at)
        if kind == "state":
            following = as_utc(sequence[i + 1][1]) if i + 1 < len(sequence) else min(now, at + timedelta(seconds=hold))
            until = min(following, at + timedelta(seconds=hold), end)
            _spread(out, at, until, start, end, "obs_s")
            _spread(out, at, until, start, end)
            if value >= 0.5:
                _spread(out, at, until, start, end, "on_s")
        gap = (at - as_utc(last[1])).total_seconds() if last is not None else None
        continuous = gap is not None and gap <= hold
        if kind == "counter" and continuous:
            _spread(out, as_utc(last[1]), at, start, end)
        elif kind == "interval":           # the amount reported for the interval that ends at the timestamp
            span = gap if continuous and (not expected or gap <= 1.2 * expected) else expected or 0
            if span:
                _spread(out, at - timedelta(seconds=span), at, start, end)
        elif kind == "instant":            # a sample stands for the time until the next one, at most one interval
            ahead = (as_utc(sequence[i + 1][1]) - at).total_seconds() if i + 1 < len(sequence) else None
            if ahead is not None and ahead <= (1.2 * expected if expected else hold):
                span = ahead
            else:
                span = expected or 0
            if span:
                _spread(out, at, min(at + timedelta(seconds=span), now), start, end)
        stamp = at - TICK if consumption else at
        if not start <= stamp < end:
            last = (value, at)
            continue
        cell = out[bucket_of(stamp)]
        cell["n"] += 1
        marks = {f for f in flags if f in flagged}
        if kind == "state":
            if i + 1 < len(sequence) and as_utc(sequence[i + 1][1]) - at > timedelta(seconds=hold):
                marks.add("gap")
        elif kind == "counter":
            if last is not None:
                delta, flag = counter_step(last[0], value, defn.get("counter_max"))
                cell["delta"] += delta
                cell["resets"] += flag == "counter_reset"
                if flag:
                    marks.add(flag)
                if not continuous:
                    marks.add("gap")
                    cell["gap_delta"] += delta
        elif kind == "interval":
            cell["delta"] += value
        else:
            cell["sum"] += value
            cell["min"] = value if cell["min"] is None else min(cell["min"], value)
            cell["max"] = value if cell["max"] is None else max(cell["max"], value)
        cell["flags"] = sorted(set(cell["flags"]) | marks)
        last = (value, at)
    return out


def assess(cell, seconds):
    """(status, coverage) of a period of `seconds` described by a merged cell (or None)."""
    if cell is None or not (cell["n"] or cell["obs_s"]):
        return "unavailable", 0.0
    coverage = min(1.0, cell["cov_s"] / seconds) if seconds > 0 else 0.0
    if coverage < COMPLETE_COVERAGE or cell["resets"]:
        status = "partial"
    elif cell["gap_delta"] or set(cell["flags"]) & set(ESTIMATE_FLAGS):
        status = "estimated"
    else:
        status = "complete"
    return status, round(coverage, 4)


def period_summary(buckets, kind, start, end):
    """Total of [start, end) from 15-minute buckets, with status and coverage. The total is None when nothing was measured."""
    cell = _empty()
    for moment, stats in buckets.items():
        if start <= moment < end:
            _merge(cell, stats)
    status, coverage = assess(cell, (end - start).total_seconds())
    if status == "unavailable":
        total = None
    elif kind == "state":
        total = cell["on_s"]
    elif kind in ("counter", "interval"):
        total = cell["delta"]
    else:
        total = cell["sum"] / cell["n"] if cell["n"] else None
    return dict(total=total, status=status, coverage=coverage, resets=cell["resets"], flags=cell["flags"], observations=cell["n"])


def day_bounds(day, zone):
    """UTC bounds of one local calendar day: 23, 24 or 25 hours depending on daylight saving."""
    first = datetime.combine(day, datetime.min.time(), tzinfo=zone)
    after = datetime.combine(day + timedelta(days=1), datetime.min.time(), tzinfo=zone)
    return first.astimezone(timezone.utc), after.astimezone(timezone.utc)


def local_days(buckets, kind, zone, first_day, last_day):
    """{date: period summary} for every local day in the range, including days with no data."""
    grouped = defaultdict(dict)
    for moment, stats in buckets.items():
        grouped[period_key(moment, "day", zone).date()][moment] = stats
    out, day = {}, first_day
    while day <= last_day:
        out[day] = period_summary(grouped.get(day, {}), kind, *day_bounds(day, zone))
        day += timedelta(days=1)
    return out


def _chunks(items, size=500):
    for i in range(0, len(items), size):
        yield items[i:i + size]


def series_many(db, tenant, pairs, start, end, now=None):
    """Bucketed statistics for [start, end) of many (device, metric definition) pairs with a bounded number of queries.
    Stored rollups are used below each series' watermark; raw observations are read only from the watermark on."""
    now = now or utc_now()
    start, end = bucket_of(start), bucket_of(end + timedelta(seconds=BUCKET - 1))
    series = {}
    for device, defn in pairs:
        mark = (device.rollup_through or {}).get(defn["key"])
        mark = datetime.fromisoformat(mark) if mark else None
        series[(device.id, defn["key"])] = dict(defn=defn, raw_from=max(start, min(end, mark)) if mark else start)
    out = {key: {} for key in series}
    cached = {key: s["raw_from"] for key, s in series.items() if s["raw_from"] > start}
    for ids in _chunks(sorted({key[0] for key in cached})):
        members = set(ids)
        wanted = [(key, until) for key, until in cached.items() if key[0] in members]
        # Only the requested metrics are fetched, and the stored JSON is parsed with orjson: large sites read millions of rows.
        for device_id, name, moment, stats in db.execute(
                select(HwRollup.device_id, HwRollup.metric, HwRollup.bucket, cast(HwRollup.stats, Text)).where(
                    HwRollup.tenant == tenant, HwRollup.device_id.in_(ids), HwRollup.metric.in_(sorted({k[1] for k, _ in wanted})),
                    HwRollup.bucket >= start, HwRollup.bucket < max(until for _, until in wanted))):
            until = cached.get((device_id, name))
            moment = as_utc(moment)
            if until and moment < until:
                out[(device_id, name)][moment] = orjson.loads(stats)
    groups = defaultdict(list)
    for key, item in series.items():
        if item["raw_from"] < end:
            groups[item["raw_from"]].append(key)
    columns = (HwObservation.device_id, HwObservation.metric, HwObservation.value, HwObservation.observed_at, HwObservation.flags)
    for raw_from, keys in groups.items():
        lookback = timedelta(seconds=max(hold_seconds(series[k]["defn"]) for k in keys))
        names = sorted({k[1] for k in keys})
        rows = defaultdict(list)
        for ids in _chunks(sorted({k[0] for k in keys})):
            for device_id, name, value, at, flags in db.execute(select(*columns).where(
                    HwObservation.tenant == tenant, HwObservation.device_id.in_(ids), HwObservation.metric.in_(names),
                    HwObservation.observed_at >= raw_from - lookback, HwObservation.observed_at <= end + lookback)
                    .order_by(HwObservation.observed_at, HwObservation.id)):
                rows[(device_id, name)].append((value, as_utc(at), flags))
        for key in keys:
            found = rows.get(key, [])
            earlier = [r for r in found if r[1] < raw_from]
            current = [r for r in found if r[1] >= raw_from]
            defn = series[key]["defn"]
            if not current and defn["kind"] != "state":
                continue
            previous = (earlier[-1][0], earlier[-1][1]) if earlier else None
            if previous is None:                       # the preceding reading is older than the look-back: one indexed query
                row = db.execute(select(HwObservation.value, HwObservation.observed_at).where(
                    HwObservation.device_id == key[0], HwObservation.tenant == tenant, HwObservation.metric == key[1],
                    HwObservation.observed_at < raw_from).order_by(HwObservation.observed_at.desc()).limit(1)).first()
                previous = (row[0], as_utc(row[1])) if row else None
            for moment, stats in compute_buckets(defn, previous, current, raw_from, end, now).items():
                out[key][moment] = stats
    return out


class SeriesWindow:
    """`series_many` for a caller that reads a whole site's series one after another, in the order of `pairs`: only `size`
    of them are held at a time, so memory does not grow with the product of devices and days."""

    def __init__(self, db, tenant, pairs, start, end, now=None, size=100):
        self.db, self.tenant, self.pairs, self.size = db, tenant, pairs, size
        self.start, self.end, self.now = start, end, now or utc_now()
        self.position = {(device.id, defn["key"]): index for index, (device, defn) in enumerate(pairs)}
        self.held = {}

    def __getitem__(self, key):
        if key not in self.held:
            first = self.position[key]
            self.held = {}                                    # release the previous window before loading the next
            self.held = series_many(self.db, self.tenant, self.pairs[first:first + self.size], self.start, self.end, self.now)
        return self.held[key]


def series_stats(db, device, defn, start, end, now=None):
    """Bucketed statistics for [start, end) of one series."""
    return series_many(db, device.tenant, [(device, defn)], start, end, now)[(device.id, defn["key"])]


def latest_many(db, tenant, pairs, as_of):
    """{(device_id, metric): (value, observed_at)} of the newest reading at or before `as_of`. Series reporting within
    their hold window are found by one query; only silent series cost an individual indexed lookup."""
    out = {}
    keys = {(d.id, m["key"]) for d, m in pairs}
    if not keys:
        return out
    since = as_of - timedelta(seconds=max(hold_seconds(m) for _, m in pairs))
    for ids in _chunks(sorted({k[0] for k in keys})):
        newest = select(HwObservation.device_id, HwObservation.metric, func.max(HwObservation.observed_at).label("at")).where(
            HwObservation.tenant == tenant, HwObservation.device_id.in_(ids), HwObservation.observed_at >= since,
            HwObservation.observed_at <= as_of).group_by(HwObservation.device_id, HwObservation.metric).subquery()
        for device_id, name, value, at in db.execute(select(
                HwObservation.device_id, HwObservation.metric, HwObservation.value, HwObservation.observed_at).join(
                newest, and_(HwObservation.device_id == newest.c.device_id, HwObservation.metric == newest.c.metric,
                             HwObservation.observed_at == newest.c.at))):
            if (device_id, name) in keys:
                out[(device_id, name)] = (value, as_utc(at))
    for device_id, name in keys - set(out):
        row = db.execute(select(HwObservation.value, HwObservation.observed_at).where(
            HwObservation.device_id == device_id, HwObservation.tenant == tenant, HwObservation.metric == name,
            HwObservation.observed_at <= as_of).order_by(HwObservation.observed_at.desc()).limit(1)).first()
        if row:
            out[(device_id, name)] = (row[0], as_utc(row[1]))
    return out


@lru_cache(maxsize=65536)
def period_key(moment, resolution, zone):
    """Local period containing a UTC bucket start. Cached because every meter of a site shares the same bucket times."""
    local = moment.astimezone(zone)
    if resolution == "hour":
        # A fixed UTC offset keeps the two hours of a daylight-saving fall-back distinct; equal zoneinfo wall times would merge.
        key = local.replace(minute=0, second=0, microsecond=0)
        return key.replace(tzinfo=timezone(key.utcoffset()))
    if resolution == "day":
        return local.replace(hour=0, minute=0, second=0, microsecond=0)
    return local.replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def fold(buckets, resolution, zone):
    result = {}
    for moment, stats in sorted(buckets.items()):
        key = period_key(moment, resolution, zone)
        cell = result.get(key)
        if cell is None:
            cell = result[key] = _empty()
        _merge(cell, stats)
    return result


def _site_zone(db, device):
    row = current_config(db, db.get(Site, device.site_id))
    return ZoneInfo(row.config["timezone"] if row else "UTC")


def bucket_end(key, resolution):
    if resolution == "hour":
        return (key.astimezone(timezone.utc) + timedelta(hours=1)).astimezone(key.tzinfo)
    if resolution == "day":
        return (key.replace(tzinfo=None) + timedelta(days=1)).replace(tzinfo=key.tzinfo)
    first = key.replace(tzinfo=None)
    return (first.replace(year=first.year + (first.month == 12), month=first.month % 12 + 1)).replace(tzinfo=key.tzinfo)


def render_bucket(defn, key, stats, resolution, start, end):
    first, after = key.astimezone(timezone.utc), bucket_end(key, resolution).astimezone(timezone.utc)
    clipped = first < start or after > end
    status, coverage = assess(stats, (after - first).total_seconds())     # the true local period length, DST included
    if clipped and status != "unavailable":
        status = "partial"
    out = dict(start=key.isoformat(), observations=stats["n"], flags=stats["flags"], partial=status != "complete",
               status=status, coverage=coverage)
    kind = defn["kind"]
    if kind in ("counter", "interval"):
        out.update(total=stats["delta"] if stats["n"] else None, resets=stats["resets"])
    elif kind == "instant":
        out.update(average=stats["sum"] / stats["n"] if stats["n"] else None, minimum=stats["min"], maximum=stats["max"])
    else:
        out.update(on_seconds=stats["on_s"] if stats["n"] or stats["obs_s"] else None, observed_seconds=stats["obs_s"])
    return out


@router.get("/devices/{device_id}/aggregates")
def aggregates(device_id: str, metric: str, resolution: Literal["hour", "day", "month"], member: Member = Depends(require_member),
               start: datetime | None = None, end: datetime | None = None):
    limit_days = {"hour": 31, "day": 366, "month": 1830}[resolution]
    start, end = _range(start, end, default_days=1, maximum_days=limit_days)
    with Session(engine) as db:
        device = owned_device(db, device_id, member)
        defn = _metric(device, metric)
        zone = _site_zone(db, device)
        folded = fold(series_stats(db, device, defn, start, end), resolution, zone)
        return dict(device_id=device.id, metric=metric, resolution=resolution, timezone=zone.key,
                    unit=canonical_unit(defn["quantity"], defn.get("custom_unit")), kind=defn["kind"],
                    data_origin="simulated" if device.simulated else "real",
                    coverage_basis="configured_interval" if defn.get("expected_interval_s") else "assumed_hourly",
                    buckets=[render_bucket(defn, k, v, resolution, start, end) for k, v in folded.items() if v["n"] or v["obs_s"]])


# --------------------------------------------------------------- retention and rollups
def run_maintenance(tenant, now=None, progress=None):
    """Persist closed rollups, then apply the site's retention policy. Scoped strictly to one tenant. Each device is one
    transaction holding the device row lock (ingestion takes the same lock), so an interrupted run loses nothing, repeats
    nothing and cannot advance a watermark past readings it did not see."""
    now = now or utc_now()
    summary = dict(rollups_written=0, raw_deleted=0, rollups_deleted=0)
    with Session(engine) as db:
        ids = db.scalars(select(HwDevice.id).where(HwDevice.tenant == tenant).order_by(HwDevice.id)).all()
    for device_id in ids:
        if progress:
            progress()                  # a long pass (a large first backfill takes minutes) must still show signs of life
        with Session(engine) as db:
            device = db.scalar(select(HwDevice).where(HwDevice.id == device_id, HwDevice.tenant == tenant).with_for_update())
            site = db.scalar(select(Site).where(Site.id == device.site_id, Site.tenant == tenant))
            row = current_config(db, site)
            policy = row.config["policies"] if row else {"raw_retention_days": 90, "rollup_retention_days": 1095}
            raw_cutoff = bucket_of(now - timedelta(days=policy["raw_retention_days"]))
            for defn in device.metrics:
                key = defn["key"]
                # A bucket is closed only once the reading that proves its coverage can no longer be on its way.
                closed = bucket_of(now - max(timedelta(hours=1), timedelta(seconds=hold_seconds(defn) + BUCKET)))
                through = dict(device.rollup_through or {})
                cursor = datetime.fromisoformat(through[key]) if key in through else None
                if cursor is None:
                    first = db.scalar(select(HwObservation.observed_at).where(HwObservation.device_id == device.id, HwObservation.metric == key)
                                      .order_by(HwObservation.observed_at).limit(1))
                    cursor = bucket_of(as_utc(first) - TICK) if first is not None else closed
                while cursor < closed:
                    chunk_end = min(closed, cursor + timedelta(days=7))
                    stats = series_stats(db, device, defn, cursor, chunk_end, now)
                    cached = set(as_utc(b) for b in db.scalars(select(HwRollup.bucket).where(
                        HwRollup.device_id == device.id, HwRollup.metric == key, HwRollup.bucket >= cursor, HwRollup.bucket < chunk_end)))
                    for moment, value in stats.items():
                        if moment not in cached and cursor <= moment < chunk_end:
                            db.add(HwRollup(device_id=device.id, metric=key, bucket=moment, tenant=tenant, stats=value))
                            summary["rollups_written"] += 1
                    cursor = chunk_end
                    device.rollup_through = {**(device.rollup_through or {}), key: cursor.isoformat()}
                    db.flush()
                device.rollup_through = {**(device.rollup_through or {}), key: cursor.isoformat()}
                db.flush()
                # Raw evidence is removed only where the watermark shows a rollup already covers it.
                removed = db.execute(delete(HwObservation).where(HwObservation.device_id == device.id, HwObservation.tenant == tenant,
                                                                 HwObservation.metric == key, HwObservation.observed_at < min(raw_cutoff, cursor)))
                summary["raw_deleted"] += removed.rowcount
                old = db.execute(delete(HwRollup).where(HwRollup.device_id == device.id, HwRollup.tenant == tenant, HwRollup.metric == key,
                                                        HwRollup.bucket < bucket_of(now - timedelta(days=policy["rollup_retention_days"]))))
                summary["rollups_deleted"] += old.rowcount
            db.execute(delete(HwBatch).where(HwBatch.device_id == device.id, HwBatch.tenant == tenant,
                                            HwBatch.received_at < now - timedelta(days=policy["raw_retention_days"])))
            db.commit()
    return summary


@router.post("/maintenance/run")
def maintenance(member: Member = Depends(require_member)):
    admin(member)
    if member.sites is not None:
        raise HTTPException(403, "Maintenance affects every site and needs a tenant-wide administrator.")
    summary = run_maintenance(member.tenant)
    log_access(member.tenant, member.subject, "telemetry_maintenance")
    return summary


# -------------------------------------------------------------------------- analysis
OPS = {">": lambda a, b: a > b, ">=": lambda a, b: a >= b, "<": lambda a, b: a < b, "<=": lambda a, b: a <= b}


def _matches(threshold, device, defn, zone_ids):
    wanted = threshold["quantity"]
    ok = defn["quantity"] == wanted or (wanted.startswith("custom:") and defn["quantity"] == "custom" and defn["key"] == wanted[7:])
    return ok and (not threshold.get("zone_id") or device.zone_id in zone_ids)


def evaluate_site(db, site, config, as_of):
    """Threshold, stale-sensor and calibration findings. Evidence only; nothing is inferred beyond configuration."""
    zone = ZoneInfo(config["timezone"])
    zones = db.scalars(select(Zone).where(Zone.site_id == site.id, Zone.tenant == site.tenant)).all()
    devices = db.scalars(select(HwDevice).where(HwDevice.site_id == site.id, HwDevice.tenant == site.tenant, HwDevice.status == "active")).all()
    findings = []
    newest = latest_many(db, site.tenant, [(d, m) for d in devices for m in d.metrics], as_of)
    stored = defaultdict(list)
    for row in db.scalars(select(HwCalibration).where(HwCalibration.tenant == site.tenant, HwCalibration.device_id.in_([d.id for d in devices]))):
        stored[row.device_id].append(row)
    hour_end = as_of.astimezone(zone).replace(minute=0, second=0, microsecond=0)
    for device in devices:
        calibrations = stored[device.id]
        for defn in device.metrics:
            latest = newest.get((device.id, defn["key"]))
            common = dict(device_id=device.id, metric=defn["key"], data_origin="simulated" if device.simulated else "real")
            interval = defn.get("expected_interval_s")
            if interval and (latest is None or (as_of - as_utc(latest[1])).total_seconds() > 2 * interval):
                findings.append(dict(common, type="stale_sensor", severity="warning", last_observed_at=as_utc(latest[1]).isoformat() if latest else None,
                                     basis="No observation within twice the expected interval."))
            cal = _calibration_flags(calibrations, defn["key"], as_of)
            if cal:
                findings.append(dict(common, type=cal, severity="warning", basis="Calibration evidence is missing, expired or failed."))
            for t in config["thresholds"]:
                if not _matches(t, device, defn, descendants(zones, t.get("zone_id"))):
                    continue
                value, basis, stamp = None, None, None
                if t["statistic"] == "latest":
                    if latest and not (interval and (as_of - as_utc(latest[1])).total_seconds() > 2 * interval):
                        value, stamp, basis = latest[0], as_utc(latest[1]).isoformat(), "latest observation"
                else:
                    hours = t["window_hours"] if t["statistic"] == "min_hourly_delta" else 1
                    start = hour_end - timedelta(hours=hours)
                    folded = fold(series_stats(db, device, defn, start.astimezone(timezone.utc), hour_end.astimezone(timezone.utc), as_of), "hour", zone)
                    cells = [folded.get(start + timedelta(hours=h)) for h in range(hours)]
                    if any(c is None or not (c["n"] or c["obs_s"]) for c in cells):
                        continue
                    # Catch-up consumption after a gap belongs to no single hour; a lower limit needs fully measured hours.
                    if any(c["gap_delta"] for c in cells) or (t["comparator"] in ("<", "<=") and any(assess(c, 3600)[0] == "partial" for c in cells)):
                        continue
                    if t["outside_schedule"] and any(is_open(config, (start + timedelta(hours=h, minutes=30))) for h in range(hours)):
                        continue
                    field = "on_s" if t["statistic"] == "hourly_on_seconds" else "delta"
                    value = min(c[field] for c in cells)
                    stamp, basis = hour_end.isoformat(), "%s over %d complete hour(s)" % (t["statistic"], hours)
                if value is not None and OPS[t["comparator"]](value, t["value"]):
                    findings.append(dict(common, type="threshold", threshold_id=t["id"], severity=t["severity"], value=value,
                                         comparator=t["comparator"], limit=t["value"], evaluated_at=stamp, basis=basis,
                                         unit=canonical_unit(defn["quantity"], defn.get("custom_unit"))))
    return findings


def descendants(zones, root):
    if not root:
        return set()
    found, frontier = {root}, [root]
    while frontier:
        frontier = [z.id for z in zones if z.parent_id in frontier and z.id not in found]
        found.update(frontier)
    return found


@router.get("/sites/{site_id}/analysis")
def site_analysis(site_id: str, member: Member = Depends(require_member), as_of: datetime | None = None):
    with Session(engine) as db:
        site = owned_site(db, site_id, member)
        moment = as_utc(as_of) if as_of else utc_now()
        if moment > utc_now() + FUTURE_TOLERANCE:
            raise HTTPException(422, "as_of cannot be in the future.")
        config = current_config(db, site)
        return dict(site_id=site.id, data_origin=site.data_origin, as_of=moment.isoformat(), config_version=config.version,
                    note="Findings are evidence for authorized staff review, not confirmed faults or savings.",
                    findings=evaluate_site(db, site, config.config, moment))


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Apply rollup and retention policies for one tenant.")
    parser.add_argument("--tenant", required=True)
    print(run_maintenance(parser.parse_args().tenant))
