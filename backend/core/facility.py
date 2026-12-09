"""Configuration-driven facility model: Tenant -> Site -> Zone -> Subzone -> Asset -> Device.

Templates only suggest structure. Every facility-specific behaviour comes from a validated,
versioned site configuration; nothing here fabricates operational data.
"""
import json
import secrets
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Annotated, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import AwareDatetime, Field, StringConstraints, field_validator, model_validator
from sqlalchemy import (JSON, Boolean, CheckConstraint, Column, DateTime, ForeignKeyConstraint, Index, Integer, String, Text,
                        UniqueConstraint, func, select)
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from core.auth import Member, require_member, require_org_wide
from core.database import Base, engine, log_access
from core.recovery import Input, Name, admin
from core.units import QUANTITIES

router = APIRouter(prefix="/v1", tags=["Facility"])
TEMPLATE_FILE = Path(__file__).resolve().parent.parent / "data" / "facility_templates.json"
FACILITY_TYPES = ("university", "apartment", "hotel", "office", "hospital", "industrial", "commercial", "custom")
MODULES = ("waste_to_wealth", "water", "energy", "benchmarking", "regen_score", "hardware", "reporting")
RESOURCES = ("water", "electricity", "waste", "fuel", "gas", "compressed_air", "solar", "other")
DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
MAX_DEPTH = 12
Clock = Annotated[str, StringConstraints(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")]
# Names that are stored in 64-character columns, or form part of a composed alert key.
Short = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)]


# ----------------------------------------------------------------- configuration schema
class Address(Input):
    line1: Name | None = None
    locality: Name | None = None
    state: Name | None = None
    country: Name | None = None


class Schedule(Input):
    name: Name
    days: list[Literal["mon", "tue", "wed", "thu", "fri", "sat", "sun"]] = Field(min_length=1, max_length=7)
    start: Clock
    end: Clock

    @model_validator(mode="after")
    def ordered(self):
        if self.start >= self.end:
            raise ValueError("A schedule window must end after it starts; split overnight windows in two.")
        return self


class Holiday(Input):
    date: date
    name: Name


class Stream(Input):
    resource: Literal[RESOURCES]
    sources: list[Name] = Field(default_factory=list, max_length=50)


class Tariff(Input):
    resource: Literal[RESOURCES]
    unit: Name
    price_minor_per_unit: int = Field(ge=0, le=10**9)
    valid_from: date
    valid_to: date | None = None
    source: Name


class EmissionFactor(Input):
    resource: Literal["water", "electricity"]
    unit: Literal["L", "kL", "m3", "kWh"]
    kg_co2e_per_unit: float = Field(ge=0, le=10000, allow_inf_nan=False)
    valid_from: date
    source: Name

    @model_validator(mode="after")
    def compatible(self):
        if (self.unit == "kWh") != (self.resource == "electricity"):
            raise ValueError("Emission factor unit does not measure the resource.")
        return self


class Threshold(Input):
    id: Short
    quantity: str = Field(min_length=1, max_length=64)
    statistic: Literal["latest", "hourly_delta", "hourly_on_seconds", "min_hourly_delta"] = "latest"
    comparator: Literal[">", ">=", "<", "<="]
    value: float = Field(allow_inf_nan=False)
    severity: Literal["info", "warning", "critical"] = "warning"
    window_hours: int = Field(default=1, ge=1, le=168)
    outside_schedule: bool = False
    zone_id: str | None = Field(default=None, max_length=32)

    @field_validator("quantity")
    @classmethod
    def known(cls, v):
        if v not in QUANTITIES and not v.startswith("custom:"):
            raise ValueError("Unknown quantity; use a built-in quantity or custom:<metric key>.")
        return v


class OperatingContext(Input):
    label: Name | None = None
    denominator: Name | None = None
    value: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    source: Name | None = None

    @model_validator(mode="after")
    def evidenced(self):
        if self.value is not None and (not self.denominator or not self.source):
            raise ValueError("A denominator value needs its name and source.")
        return self


class Policies(Input):
    raw_retention_days: int = Field(default=90, ge=1, le=3650)
    rollup_retention_days: int = Field(default=1095, ge=1, le=36500)
    require_staff_approval: bool = True
    allow_cloud_ai: bool = False

    @model_validator(mode="after")
    def retained(self):
        if self.rollup_retention_days < self.raw_retention_days:
            raise ValueError("Rollups must be retained at least as long as raw observations.")
        return self


class FacilityConfig(Input):
    facility_type: Literal[FACILITY_TYPES]
    template: str | None = Field(default=None, max_length=64)
    address: Address = Field(default_factory=Address)
    pin: Annotated[str, StringConstraints(pattern=r"^[1-9][0-9]{5}$")] | None = None
    timezone: str
    currency: Annotated[str, StringConstraints(pattern=r"^[A-Z]{3}$")]
    units: dict[str, str] = Field(default_factory=dict)
    operating_context: OperatingContext = Field(default_factory=OperatingContext)
    schedules: list[Schedule] = Field(default_factory=list, max_length=50)
    holidays: list[Holiday] = Field(default_factory=list, max_length=400)
    resource_streams: list[Stream] = Field(default_factory=list, max_length=20)
    tariffs: list[Tariff] = Field(default_factory=list, max_length=200)
    emission_factors: list[EmissionFactor] = Field(default_factory=list, max_length=100)
    thresholds: list[Threshold] = Field(default_factory=list, max_length=200)
    policies: Policies = Field(default_factory=Policies)
    modules: list[Literal[MODULES]] = Field(default_factory=lambda: list(MODULES), max_length=len(MODULES))
    kpis: list[Name] = Field(default_factory=list, max_length=50)

    @field_validator("timezone")
    @classmethod
    def zone_exists(cls, v):
        try:
            ZoneInfo(v)
        except (ZoneInfoNotFoundError, ValueError, OSError):
            raise ValueError("Unknown IANA timezone.")
        return v

    @model_validator(mode="after")
    def consistent(self):
        for quantity, unit in self.units.items():
            if quantity not in QUANTITIES or unit not in QUANTITIES[quantity].units:
                raise ValueError("Unsupported preferred unit for " + quantity + ".")
        if len({h.date for h in self.holidays}) != len(self.holidays):
            raise ValueError("Duplicate holiday dates.")
        if len({t.id for t in self.thresholds}) != len(self.thresholds):
            raise ValueError("Duplicate threshold identifiers.")
        if len(set(self.modules)) != len(self.modules):
            raise ValueError("Duplicate modules.")
        if "waste_to_wealth" in self.modules and self.pin is None:
            raise ValueError("Waste-to-Wealth partner matching requires a PIN code.")
        spans = {}
        for t in self.tariffs:
            if t.valid_to is not None and t.valid_to < t.valid_from:
                raise ValueError("Tariff validity ends before it starts.")
            spans.setdefault((t.resource, t.unit), []).append((t.valid_from, t.valid_to or date.max))
        for ranges in spans.values():
            ranges.sort()
            if any(b[0] <= a[1] for a, b in zip(ranges, ranges[1:])):
                raise ValueError("Tariff validity periods overlap for a resource.")
        return self


def is_open(config, moment):
    """Whether the facility is scheduled to operate at an aware moment, per configuration only."""
    local = moment.astimezone(ZoneInfo(config["timezone"]))
    if any(h["date"] == local.date().isoformat() for h in config.get("holidays", [])):
        return False
    stamp = local.strftime("%H:%M")
    return any(DAYS[local.weekday()] in s["days"] and s["start"] <= stamp < s["end"] for s in config.get("schedules", []))


def tariff_at(config, resource, day):
    """The configured tariff valid on a date, or None. Never infers a price."""
    for t in config.get("tariffs", []):
        if t["resource"] == resource and t["valid_from"] <= day.isoformat() and (t["valid_to"] is None or day.isoformat() <= t["valid_to"]):
            return t
    return None


# ------------------------------------------------------------------------------ models
def _fk(*cols, target):
    return ForeignKeyConstraint(["tenant", *cols], [target + ".tenant", target + ".id"], ondelete="RESTRICT")


class Site(Base):
    __tablename__ = "facility_sites"
    __table_args__ = (UniqueConstraint("tenant", "id"), UniqueConstraint("tenant", "name"),
                      CheckConstraint("data_origin in ('real','simulated')", name="ck_site_origin"))
    id = Column(String(32), primary_key=True)
    tenant = Column(String(128), nullable=False, index=True)
    name = Column(String(160), nullable=False)
    facility_type = Column(String(32), nullable=False)
    data_origin = Column(String(12), nullable=False, default="real")
    archived = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))


class SiteConfigVersion(Base):
    __tablename__ = "facility_site_configs"
    __table_args__ = (UniqueConstraint("site_id", "version"), _fk("site_id", target="facility_sites"),
                      CheckConstraint("version >= 1", name="ck_config_version"))
    id = Column(Integer, primary_key=True)
    tenant = Column(String(128), nullable=False, index=True)
    site_id = Column(String(32), nullable=False)
    version = Column(Integer, nullable=False)
    config = Column(JSON, nullable=False)
    comment = Column(String(240))
    created_by = Column(String(128), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))


class Zone(Base):
    __tablename__ = "facility_zones"
    __table_args__ = (UniqueConstraint("tenant", "id"), _fk("site_id", target="facility_sites"),
                      _fk("parent_id", target="facility_zones"), Index("ix_zone_site_parent", "site_id", "parent_id"))
    id = Column(String(32), primary_key=True)
    tenant = Column(String(128), nullable=False, index=True)
    site_id = Column(String(32), nullable=False)
    parent_id = Column(String(32))
    name = Column(String(160), nullable=False)
    kind = Column(String(64), nullable=False)
    depth = Column(Integer, nullable=False, default=0)
    attributes = Column(JSON, nullable=False, default=dict)


class Asset(Base):
    __tablename__ = "facility_assets"
    __table_args__ = (UniqueConstraint("tenant", "id"), _fk("site_id", target="facility_sites"),
                      _fk("zone_id", target="facility_zones"), Index("ix_asset_site_zone", "site_id", "zone_id"))
    id = Column(String(32), primary_key=True)
    tenant = Column(String(128), nullable=False, index=True)
    site_id = Column(String(32), nullable=False)
    zone_id = Column(String(32))
    name = Column(String(160), nullable=False)
    asset_type = Column(String(64), nullable=False)
    attributes = Column(JSON, nullable=False, default=dict)
    installed_on = Column(String(10))
    retired = Column(Boolean, nullable=False, default=False)


class MaintenanceRecord(Base):
    __tablename__ = "facility_maintenance"
    __table_args__ = (_fk("asset_id", target="facility_assets"),)
    id = Column(String(32), primary_key=True)
    tenant = Column(String(128), nullable=False, index=True)
    asset_id = Column(String(32), nullable=False, index=True)
    kind = Column(String(64), nullable=False)
    reference = Column(String(160), nullable=False)
    performed_at = Column(DateTime(timezone=True), nullable=False)
    notes = Column(Text)
    recorded_by = Column(String(128), nullable=False)


class CustomTemplate(Base):
    __tablename__ = "facility_templates"
    __table_args__ = (UniqueConstraint("tenant", "key"),)
    id = Column(String(32), primary_key=True)
    tenant = Column(String(128), nullable=False, index=True)
    key = Column(String(64), nullable=False)
    body = Column(JSON, nullable=False)


# --------------------------------------------------------------------------- templates
def builtin_templates():
    return json.loads(TEMPLATE_FILE.read_text(encoding="utf-8"))["templates"]


class TemplateInput(Input):
    key: Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9_-]{1,63}$")]
    name: Name
    facility_type: Literal[FACILITY_TYPES]
    suggested_zones: list[dict] = Field(default_factory=list, max_length=100)
    suggested_equipment: list[Name] = Field(default_factory=list, max_length=100)
    suggested_schedules: list[Schedule] = Field(default_factory=list, max_length=20)
    operating_contexts: list[Name] = Field(default_factory=list, max_length=20)
    resource_streams: list[Name] = Field(default_factory=list, max_length=20)
    kpis: list[Name] = Field(default_factory=list, max_length=50)
    denominators: list[Name] = Field(default_factory=list, max_length=20)


def find_template(db, tenant, key):
    row = db.scalar(select(CustomTemplate).where(CustomTemplate.tenant == tenant, CustomTemplate.key == key))
    if row:
        return row.body
    return next((t for t in builtin_templates() if t["key"] == key), None)


@router.get("/facility-templates")
def list_templates(member: Member = Depends(require_member)):
    with Session(engine) as db:
        custom = [dict(r.body, origin="custom") for r in db.scalars(select(CustomTemplate).where(CustomTemplate.tenant == member.tenant).limit(200))]
    return {"note": "Suggestions only. Nothing here is operational data.",
            "templates": [dict(t, origin="builtin") for t in builtin_templates()] + custom}


@router.post("/facility-templates", status_code=201)
def save_template(body: TemplateInput, member: Member = Depends(require_member)):
    admin(member)
    require_org_wide(member)                                        # a template is shared by the whole organization
    with Session(engine) as db:
        db.add(CustomTemplate(id=secrets.token_hex(16), tenant=member.tenant, key=body.key, body=body.model_dump(mode="json")))
        try:
            db.commit()
        except IntegrityError:
            raise HTTPException(409, "A template with this key already exists.")
    return {"key": body.key}


# ------------------------------------------------------------------------------ helpers
def owned_site(db, site_id, member):
    site = db.scalar(select(Site).where(Site.id == site_id, Site.tenant == member.tenant))
    if site is None or not member.can(site.id):
        raise HTTPException(404, "Site unavailable.")
    return site


def current_config(db, site):
    row = db.scalar(select(SiteConfigVersion).where(SiteConfigVersion.site_id == site.id, SiteConfigVersion.tenant == site.tenant)
                    .order_by(SiteConfigVersion.version.desc()).limit(1))
    return row


def _site_view(site, version=None):
    return dict(id=site.id, name=site.name, facility_type=site.facility_type, data_origin=site.data_origin,
                archived=site.archived, config_version=version)


def _create_zones(db, site, nodes, parent=None, depth=0, budget=None):
    budget = budget if budget is not None else [2000]
    if depth >= MAX_DEPTH:
        raise HTTPException(422, "Zone nesting is too deep.")
    for node in nodes:
        budget[0] -= 1
        if budget[0] < 0:
            raise HTTPException(422, "Template has too many zones.")
        try:
            name, kind = str(node["name"])[:160], str(node.get("kind", "area"))[:64]
        except (KeyError, TypeError):
            raise HTTPException(422, "Invalid template zone.")
        zone = Zone(id=secrets.token_hex(16), tenant=site.tenant, site_id=site.id, parent_id=parent.id if parent else None,
                    name=name, kind=kind, depth=depth, attributes={"origin": "template"})
        db.add(zone)
        db.flush()
        _create_zones(db, site, node.get("children", []), zone, depth + 1, budget)


# --------------------------------------------------------------------------------- sites
class SiteInput(Input):
    name: Name
    data_origin: Literal["real", "simulated"] = "real"
    template: str | None = Field(default=None, max_length=64)
    apply_template_zones: bool = False
    config: FacilityConfig


@router.post("/sites", status_code=201)
def create_site(body: SiteInput, member: Member = Depends(require_member)):
    admin(member)
    if member.sites is not None:
        raise HTTPException(403, "Creating sites needs tenant-wide administration.")
    config = body.config.model_dump(mode="json")
    with Session(engine) as db:
        template = None
        if body.template:
            template = find_template(db, member.tenant, body.template)
            if template is None:
                raise HTTPException(422, "Unknown template.")
            config["template"] = body.template
            if not config["schedules"] and template.get("suggested_schedules"):
                config["schedules"] = template["suggested_schedules"]
            if not config["kpis"]:
                config["kpis"] = template.get("kpis", [])
            if not config["resource_streams"]:
                config["resource_streams"] = [dict(resource=r, sources=[]) for r in template.get("resource_streams", []) if r in RESOURCES]
            config = FacilityConfig.model_validate(config).model_dump(mode="json")
        site = Site(id=secrets.token_hex(16), tenant=member.tenant, name=body.name, facility_type=config["facility_type"],
                    data_origin=body.data_origin)
        db.add(site)
        try:
            db.flush()
        except IntegrityError:
            raise HTTPException(409, "A site with this name already exists.")
        db.add(SiteConfigVersion(tenant=member.tenant, site_id=site.id, version=1, config=config,
                                 comment="Initial configuration", created_by=member.subject))
        if template and body.apply_template_zones:
            _create_zones(db, site, template.get("suggested_zones", []))
        db.commit()
        log_access(member.tenant, member.subject, "site_created")
        return _site_view(site, 1)


@router.get("/sites")
def list_sites(member: Member = Depends(require_member)):
    with Session(engine) as db:
        sites = db.scalars(select(Site).where(Site.tenant == member.tenant, member.scope(Site.id)).order_by(Site.name).limit(500)).all()
        versions = dict(db.execute(select(SiteConfigVersion.site_id, func.max(SiteConfigVersion.version))
                                   .where(SiteConfigVersion.tenant == member.tenant, SiteConfigVersion.site_id.in_([s.id for s in sites]))
                                   .group_by(SiteConfigVersion.site_id)).all())
        return [_site_view(s, versions.get(s.id)) for s in sites]


@router.get("/sites/{site_id}")
def get_site(site_id: str, member: Member = Depends(require_member)):
    with Session(engine) as db:
        site = owned_site(db, site_id, member)
        row = current_config(db, site)
        return dict(_site_view(site, row.version), config=row.config)


class ConfigUpdate(Input):
    expected_version: int = Field(ge=1)
    comment: Name
    config: FacilityConfig


@router.post("/sites/{site_id}/config")
def update_config(site_id: str, body: ConfigUpdate, member: Member = Depends(require_member)):
    admin(member)
    with Session(engine) as db:
        site = owned_site(db, site_id, member)
        row = current_config(db, site)
        if row.version != body.expected_version:
            raise HTTPException(409, "Configuration changed; reload the current version.")
        new_version = row.version + 1
        db.add(SiteConfigVersion(tenant=member.tenant, site_id=site.id, version=new_version,
                                 config=body.config.model_dump(mode="json"), comment=body.comment, created_by=member.subject))
        site.facility_type = body.config.facility_type
        try:
            db.commit()
        except IntegrityError:
            raise HTTPException(409, "Configuration changed; reload the current version.")
    log_access(member.tenant, member.subject, "config_updated")
    return {"version": new_version}


@router.get("/sites/{site_id}/config/versions")
def config_versions(site_id: str, member: Member = Depends(require_member)):
    with Session(engine) as db:
        owned_site(db, site_id, member)
        rows = db.scalars(select(SiteConfigVersion).where(SiteConfigVersion.site_id == site_id, SiteConfigVersion.tenant == member.tenant)
                          .order_by(SiteConfigVersion.version.desc()).limit(200))
        return [dict(version=r.version, comment=r.comment, created_by=r.created_by, created_at=r.created_at.isoformat()) for r in rows]


@router.get("/sites/{site_id}/config/{version}")
def config_at(site_id: str, version: int, member: Member = Depends(require_member)):
    with Session(engine) as db:
        owned_site(db, site_id, member)
        row = db.scalar(select(SiteConfigVersion).where(SiteConfigVersion.site_id == site_id, SiteConfigVersion.tenant == member.tenant,
                                                        SiteConfigVersion.version == version))
        if row is None:
            raise HTTPException(404, "Configuration version unavailable.")
        return dict(version=row.version, config=row.config, comment=row.comment)


# --------------------------------------------------------------------------------- zones
class ZoneInput(Input):
    name: Name
    kind: Short = "area"
    parent_id: str | None = Field(default=None, max_length=32)
    attributes: dict[str, str | int | float | bool | None] = Field(default_factory=dict, max_length=40)


def owned_zone(db, zone_id, member, site_id=None):
    stmt = select(Zone).where(Zone.id == zone_id, Zone.tenant == member.tenant)
    if site_id:
        stmt = stmt.where(Zone.site_id == site_id)
    zone = db.scalar(stmt)
    if zone is None or not member.can(zone.site_id):
        raise HTTPException(404, "Zone unavailable.")
    return zone


def _zone_view(z):
    return dict(id=z.id, site_id=z.site_id, parent_id=z.parent_id, name=z.name, kind=z.kind, depth=z.depth, attributes=z.attributes)


LAYOUT_KEYS = ("x", "y", "width", "depth", "height")


def zone_layout(attributes):
    """The saved schematic placement of a zone, or None. These are drawing units, never surveyed dimensions."""
    values = {key: (attributes or {}).get("layout_" + key) for key in LAYOUT_KEYS}
    return values if all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in values.values()) else None


class Layout(Input):
    x: float = Field(ge=-200, le=200, allow_inf_nan=False)
    y: float = Field(ge=-200, le=200, allow_inf_nan=False)
    width: float = Field(ge=0.2, le=200, allow_inf_nan=False)
    depth: float = Field(ge=0.2, le=200, allow_inf_nan=False)
    height: float = Field(ge=0.1, le=50, allow_inf_nan=False)


class LayoutInput(Input):
    layout: Layout | None


@router.post("/zones/{zone_id}/layout")
def set_layout(zone_id: str, body: LayoutInput, member: Member = Depends(require_member)):
    """Save or clear (null) where the Digital Twin draws a zone. Presentation only; no calculation reads it."""
    admin(member)
    with Session(engine) as db:
        zone = owned_zone(db, zone_id, member)
        kept = {k: v for k, v in (zone.attributes or {}).items() if k not in {"layout_" + key for key in LAYOUT_KEYS}}
        zone.attributes = {**kept, **({"layout_" + k: v for k, v in body.layout.model_dump().items()} if body.layout else {})}
        db.commit()
        return dict(_zone_view(zone), layout=zone_layout(zone.attributes))


@router.post("/sites/{site_id}/zones", status_code=201)
def create_zone(site_id: str, body: ZoneInput, member: Member = Depends(require_member)):
    admin(member)
    with Session(engine) as db:
        owned_site(db, site_id, member)
        parent = owned_zone(db, body.parent_id, member, site_id) if body.parent_id else None
        depth = parent.depth + 1 if parent else 0
        if depth >= MAX_DEPTH:
            raise HTTPException(422, "Zone nesting is too deep.")
        zone = Zone(id=secrets.token_hex(16), tenant=member.tenant, site_id=site_id, parent_id=body.parent_id, name=body.name,
                    kind=body.kind, depth=depth, attributes=body.attributes)
        db.add(zone)
        db.commit()
        return _zone_view(zone)


class MoveZone(Input):
    parent_id: str | None = Field(max_length=32)


@router.post("/zones/{zone_id}/move")
def move_zone(zone_id: str, body: MoveZone, member: Member = Depends(require_member)):
    admin(member)
    with Session(engine) as db:
        zone = owned_zone(db, zone_id, member)
        parent = owned_zone(db, body.parent_id, member, zone.site_id) if body.parent_id else None
        rows = db.scalars(select(Zone).where(Zone.site_id == zone.site_id, Zone.tenant == member.tenant)).all()
        subtree, frontier = {zone.id}, [zone.id]
        while frontier:
            frontier = [z.id for z in rows if z.parent_id in frontier and z.id not in subtree]
            subtree.update(frontier)
        if parent and parent.id in subtree:
            raise HTTPException(422, "A zone cannot move beneath itself.")
        shift = (parent.depth + 1 if parent else 0) - zone.depth
        if max(z.depth for z in rows if z.id in subtree) + shift >= MAX_DEPTH:
            raise HTTPException(422, "Zone nesting is too deep.")
        zone.parent_id = body.parent_id
        for z in rows:
            if z.id in subtree:
                z.depth += shift
        db.commit()
        return _zone_view(zone)


@router.get("/sites/{site_id}/zones")
def list_zones(site_id: str, member: Member = Depends(require_member)):
    with Session(engine) as db:
        owned_site(db, site_id, member)
        rows = db.scalars(select(Zone).where(Zone.site_id == site_id, Zone.tenant == member.tenant).order_by(Zone.depth, Zone.name).limit(5000))
        return [_zone_view(z) for z in rows]


# -------------------------------------------------------------------------------- assets
class AssetInput(Input):
    name: Name
    asset_type: Short
    zone_id: str | None = Field(default=None, max_length=32)
    installed_on: date | None = None
    attributes: dict[str, str | int | float | bool | None] = Field(default_factory=dict, max_length=40)


def _asset_view(a):
    return dict(id=a.id, site_id=a.site_id, zone_id=a.zone_id, name=a.name, asset_type=a.asset_type, attributes=a.attributes,
                installed_on=a.installed_on, retired=a.retired)


def owned_asset(db, asset_id, member):
    asset = db.scalar(select(Asset).where(Asset.id == asset_id, Asset.tenant == member.tenant))
    if asset is None or not member.can(asset.site_id):
        raise HTTPException(404, "Asset unavailable.")
    return asset


@router.post("/sites/{site_id}/assets", status_code=201)
def create_asset(site_id: str, body: AssetInput, member: Member = Depends(require_member)):
    admin(member)
    with Session(engine) as db:
        owned_site(db, site_id, member)
        if body.zone_id:
            owned_zone(db, body.zone_id, member, site_id)
        asset = Asset(id=secrets.token_hex(16), tenant=member.tenant, site_id=site_id, zone_id=body.zone_id, name=body.name,
                      asset_type=body.asset_type, attributes=body.attributes,
                      installed_on=body.installed_on.isoformat() if body.installed_on else None)
        db.add(asset)
        db.commit()
        return _asset_view(asset)


@router.get("/sites/{site_id}/assets")
def list_assets(site_id: str, member: Member = Depends(require_member), limit: int = Query(200, ge=1, le=1000), offset: int = Query(0, ge=0)):
    with Session(engine) as db:
        owned_site(db, site_id, member)
        rows = db.scalars(select(Asset).where(Asset.site_id == site_id, Asset.tenant == member.tenant).order_by(Asset.name).offset(offset).limit(limit))
        return [_asset_view(a) for a in rows]


class MaintenanceInput(Input):
    kind: Short
    reference: Name
    performed_at: AwareDatetime
    notes: str | None = Field(default=None, max_length=2000)


@router.post("/assets/{asset_id}/maintenance", status_code=201)
def record_maintenance(asset_id: str, body: MaintenanceInput, member: Member = Depends(require_member)):
    admin(member)
    with Session(engine) as db:
        asset = owned_asset(db, asset_id, member)
        if body.performed_at > datetime.now(timezone.utc):
            raise HTTPException(422, "Maintenance cannot be recorded in the future.")
        row = MaintenanceRecord(id=secrets.token_hex(16), tenant=member.tenant, asset_id=asset.id, kind=body.kind,
                                reference=body.reference, performed_at=body.performed_at, notes=body.notes, recorded_by=member.subject)
        db.add(row)
        db.commit()
        return {"id": row.id}


@router.get("/assets/{asset_id}/maintenance")
def list_maintenance(asset_id: str, member: Member = Depends(require_member)):
    with Session(engine) as db:
        asset = owned_asset(db, asset_id, member)
        rows = db.scalars(select(MaintenanceRecord).where(MaintenanceRecord.asset_id == asset.id, MaintenanceRecord.tenant == member.tenant)
                          .order_by(MaintenanceRecord.performed_at.desc()).limit(500))
        return [dict(id=r.id, kind=r.kind, reference=r.reference, performed_at=r.performed_at.isoformat(), notes=r.notes,
                     recorded_by=r.recorded_by) for r in rows]


@router.get("/sites/{site_id}/hierarchy")
def hierarchy(site_id: str, member: Member = Depends(require_member)):
    """Site -> zones (arbitrary depth) -> assets -> devices, scoped to the caller's tenant."""
    from core.hardware import HwDevice
    with Session(engine) as db:
        site = owned_site(db, site_id, member)
        zones = db.scalars(select(Zone).where(Zone.site_id == site_id, Zone.tenant == member.tenant).order_by(Zone.name)).all()
        assets = db.scalars(select(Asset).where(Asset.site_id == site_id, Asset.tenant == member.tenant).order_by(Asset.name)).all()
        devices = db.scalars(select(HwDevice).where(HwDevice.site_id == site_id, HwDevice.tenant == member.tenant).order_by(HwDevice.name)).all()
        by_asset, by_zone = {}, {}
        for d in devices:
            by_asset.setdefault(d.asset_id, []).append(dict(id=d.id, name=d.name, status=d.status))
            if not d.asset_id:
                by_zone.setdefault(d.zone_id, []).append(dict(id=d.id, name=d.name, status=d.status))
        asset_nodes = {}
        for a in assets:
            asset_nodes.setdefault(a.zone_id, []).append(dict(id=a.id, name=a.name, asset_type=a.asset_type, devices=by_asset.get(a.id, [])))
        nodes = {z.id: dict(id=z.id, name=z.name, kind=z.kind, layout=zone_layout(z.attributes), children=[],
                            assets=asset_nodes.get(z.id, []), devices=by_zone.get(z.id, [])) for z in zones}
        roots = []
        for z in zones:
            (nodes[z.parent_id]["children"] if z.parent_id else roots).append(nodes[z.id])
        return dict(site=_site_view(site), zones=roots, unzoned_assets=asset_nodes.get(None, []), unzoned_devices=by_zone.get(None, []))
