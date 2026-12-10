"""Self-service organization onboarding.

Authority. The database is the only source of organization membership. An identity token proves *who* someone is (and, through the
identity provider's own record, that their email was verified); what they may do comes from `org_members`. With Supabase Auth a
custom access token hook (scripts/supabase_onboarding_hook.sql) copies the caller's active membership into the token's
`app_metadata` every time a token is issued or refreshed and strips any tenant claim it did not derive itself, so editing metadata
grants nothing. With REGEN_MEMBERSHIP_SOURCE=database this module also refuses tokens the hook did not mint and re-checks the
membership row on requests (a few seconds' cache), so a revoked member loses access at once instead of at token expiry.

No route here can grant a platform-wide privilege: the creator becomes `admin` of the one organization they created, and every
facility record stays scoped by that organization's tenant id exactly as before.

Registration is open only while REGEN_SELF_SERVE_ORGS=1 *and* the `registration` platform setting is not `closed`. The setting is read
from the database on every request, so `python -m core.onboarding registration closed` takes effect immediately without a deploy.
"""
import contextlib
import os
import re
import secrets
import threading
import time
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, field_validator
from sqlalchemy import CheckConstraint, Column, DateTime, ForeignKey, Index, JSON, String, func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from core.auth import Identity, _shared, require_identity
from core.database import AccessAudit, Base, engine

router = APIRouter(prefix="/v1", tags=["Onboarding"])
DEFAULT_CAP = 25
ROLES = ("viewer", "staff", "admin")


def _now():
    return datetime.now(timezone.utc)


class Organization(Base):
    __tablename__ = "organizations"
    id = Column(String(128), primary_key=True)               # also the tenant id carried by every facility record
    name = Column(String(80), nullable=False)
    status = Column(String(16), nullable=False, default="active")
    created_by = Column(String(128), nullable=False, unique=True)   # one organization per verified account, enforced by the database
    created_at = Column(DateTime(timezone=True), nullable=False, default=_now)
    __table_args__ = (CheckConstraint("status IN ('active','suspended')", name="ck_organization_status"),)


class OrgMember(Base):
    __tablename__ = "org_members"
    org_id = Column(String(128), ForeignKey("organizations.id", ondelete="RESTRICT"), primary_key=True)
    subject = Column(String(128), primary_key=True)
    role = Column(String(16), nullable=False)
    sites = Column(JSON, nullable=False, default="*")        # "*" (organization-wide) or a list of site ids
    created_at = Column(DateTime(timezone=True), nullable=False, default=_now)
    revoked_at = Column(DateTime(timezone=True))
    __table_args__ = (CheckConstraint("role IN ('viewer','staff','admin')", name="ck_org_member_role"), Index("ix_org_members_subject", "subject"))


class PlatformSetting(Base):
    __tablename__ = "platform_settings"
    key = Column(String(64), primary_key=True)
    value = Column(String(200), nullable=False)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=_now)


# ------------------------------------------------------------------------------------------------ switches and capacity
def capacity():
    try:
        value = int(os.getenv("REGEN_MAX_ORGANIZATIONS", str(DEFAULT_CAP)))
    except ValueError:
        return DEFAULT_CAP
    return max(0, value)


def _setting(db, key):
    return db.scalar(select(PlatformSetting.value).where(PlatformSetting.key == key))


def registration_state(db):
    """'open', 'closed' (switched off) or 'full' (capacity reached). Registration is off unless a deployment turns it on."""
    if os.getenv("REGEN_SELF_SERVE_ORGS") != "1" or _setting(db, "registration") == "closed":
        return "closed"
    used = db.scalar(select(func.count()).select_from(Organization).where(Organization.status == "active"))
    return "full" if used >= capacity() else "open"


def _view(org, role=None):
    org = org if isinstance(org, dict) else dict(id=org.id, name=org.name)
    return dict(id=org["id"], name=org["name"], role=role)


def _membership(db, subject):
    return db.execute(select(Organization, OrgMember).join(OrgMember, OrgMember.org_id == Organization.id)
                      .where(OrgMember.subject == subject, OrgMember.revoked_at.is_(None), Organization.status == "active")
                      .order_by(OrgMember.created_at).limit(1)).first()


# Membership re-check for the REGEN_MEMBERSHIP_SOURCE=database mode: a revoked member is refused within `_TTL` seconds, not at token expiry.
_TTL = 5.0
_cache = {}


def membership_active(tenant, subject):
    now = time.monotonic()
    hit = _cache.get((tenant, subject))
    if hit and now - hit[0] < _TTL:
        return hit[1]
    with Session(engine) as db:
        active = db.scalar(select(func.count()).select_from(OrgMember).join(Organization, Organization.id == OrgMember.org_id)
                           .where(OrgMember.org_id == tenant, OrgMember.subject == subject, OrgMember.revoked_at.is_(None),
                                  Organization.status == "active")) == 1
    if len(_cache) > 4096:
        _cache.clear()
    _cache[(tenant, subject)] = (now, active)
    return active


def forget_membership_cache():
    _cache.clear()


# ------------------------------------------------------------------------------------------------ creation
NAME = re.compile(r"[\w][\w .,&'’()/-]{0,78}[\w.)]")


class OrganizationInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str

    @field_validator("name")
    @classmethod
    def _name(cls, value):
        value = " ".join(value.split())
        if not 2 <= len(value) <= 80 or not NAME.fullmatch(value):
            raise ValueError("Use 2 to 80 letters, digits, spaces and . , & ' ( ) / -")
        return value


_single_process = threading.Lock()   # SQLite (development and tests only) has one process and no row locks; PostgreSQL uses the advisory lock
_nothing = contextlib.nullcontext()


class RegistrationClosed(Exception):
    def __init__(self, state):
        self.state = state


class AlreadyOwner(Exception):
    def __init__(self, org):
        self.org = org


def create_organization(subject, name):
    """Create the organization, its first administrator and the audit record in one transaction, or nothing at all.
    Capacity is checked under a database lock, so concurrent registrations cannot pass the cap together. The unique
    `created_by` column makes a second organization per account impossible even if two requests race."""
    org_id = "org-" + secrets.token_hex(8)
    try:
        with (_single_process if engine.dialect.name != "postgresql" else _nothing), Session(engine) as db, db.begin():
            if engine.dialect.name == "postgresql":
                db.execute(text("SELECT pg_advisory_xact_lock(192732)"))   # held until commit: registrations are counted one at a time
            existing = db.execute(select(Organization.id, Organization.name).where(Organization.created_by == subject)).first()
            if existing is not None:
                raise AlreadyOwner(dict(id=existing.id, name=existing.name))
            state = registration_state(db)
            if state != "open":
                raise RegistrationClosed(state)
            org = Organization(id=org_id, name=name, created_by=subject)
            db.add(org)
            db.flush()
            db.add(OrgMember(org_id=org_id, subject=subject, role="admin", sites="*"))
            db.add(AccessAudit(tenant=org_id, subject=subject, action="org_created"))
        return dict(id=org_id, name=name)
    except IntegrityError:                     # a concurrent request for the same account won the race
        with Session(engine) as db:
            existing = db.execute(select(Organization.id, Organization.name).where(Organization.created_by == subject)).first()
        if existing is None:
            raise
        raise AlreadyOwner(dict(id=existing.id, name=existing.name))


# ------------------------------------------------------------------------------------------------ routes
@router.get("/registration")
def registration():
    """Public: whether new organizations can be registered now. Reveals neither counts nor who is registered."""
    with Session(engine) as db:
        return dict(registration=registration_state(db))


@router.get("/onboarding")
async def onboarding(request: Request, identity: Identity = Depends(require_identity)):
    """The verified caller's own organization (if any) and whether registration is open. Needs no organization."""
    from fastapi.concurrency import run_in_threadpool

    def read():
        with Session(engine) as db:
            row = _membership(db, identity.subject)
            return dict(registration=registration_state(db), organization=_view(row[0], row[1].role) if row else None)
    return await run_in_threadpool(read)


@router.post("/organizations", status_code=201)
async def register_organization(body: OrganizationInput, request: Request, identity: Identity = Depends(require_identity)):
    """Create the caller's organization. Needs a verified email, creates one organization per account and makes the caller its administrator.
    The caller's current token does not carry the new membership: refresh the session (or sign in again) to receive it."""
    from core import ratelimit
    from fastapi.concurrency import run_in_threadpool
    await _shared("org-create-ip", ratelimit.client_ip(request), ratelimit.allowance("REGEN_ORG_CREATES_PER_MIN", 5))
    await _shared("org-create-user", identity.subject, 3)
    try:
        org = await run_in_threadpool(create_organization, identity.subject, body.name)
    except AlreadyOwner as owned:
        raise HTTPException(409, detail=dict(message="This account already has an organization.", organization=_view(owned.org, "admin")))
    except RegistrationClosed as closed:
        message = ("Registration capacity has been reached. New organizations cannot be created right now." if closed.state == "full"
                   else "Organization registration is currently closed.")
        raise HTTPException(503, detail=dict(message=message, registration=closed.state), headers={"Retry-After": "3600"})
    return _view(org, "admin")


# ------------------------------------------------------------------------------------------------ operator commands
def set_registration(value):
    assert value in ("open", "closed")
    with Session(engine) as db, db.begin():
        row = db.get(PlatformSetting, "registration")
        if row is None:
            db.add(PlatformSetting(key="registration", value=value))
        else:
            row.value, row.updated_at = value, _now()


def adopt_owner(subject, name, tenant=None):
    """Give an account that already owns records under `tenant` a database membership (an operator action, used once for
    the original owner so their access survives the move from token metadata to database membership). Idempotent."""
    tenant = tenant or "org-" + secrets.token_hex(8)
    with Session(engine) as db, db.begin():
        org = db.get(Organization, tenant)
        if org is None:
            org = Organization(id=tenant, name=name, created_by=subject)
            db.add(org)
            db.flush()
        if db.get(OrgMember, (tenant, subject)) is None:
            db.add(OrgMember(org_id=tenant, subject=subject, role="admin", sites="*"))
        db.add(AccessAudit(tenant=tenant, subject=subject, action="owner_adopted"))
    return tenant


def set_revoked(subject, revoked=True):
    with Session(engine) as db, db.begin():
        rows = db.scalars(select(OrgMember).where(OrgMember.subject == subject)).all()
        for row in rows:
            row.revoked_at = _now() if revoked else None
            db.add(AccessAudit(tenant=row.org_id, subject=subject, action="member_revoked" if revoked else "member_restored"))
    forget_membership_cache()
    return len(rows)


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Operator commands for organization onboarding.")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("status")
    reg = sub.add_parser("registration"); reg.add_argument("value", choices=["open", "closed"])
    adopt = sub.add_parser("adopt-owner"); adopt.add_argument("--subject", required=True); adopt.add_argument("--name", required=True); adopt.add_argument("--tenant")
    for name in ("revoke", "restore"):
        sub.add_parser(name).add_argument("--subject", required=True)
    args = parser.parse_args()
    if args.command == "status":
        with Session(engine) as db:
            print("registration:", registration_state(db), "| cap:", capacity(),
                  "| active organizations:", db.scalar(select(func.count()).select_from(Organization).where(Organization.status == "active")))
    elif args.command == "registration":
        set_registration(args.value); print("registration setting:", args.value)
    elif args.command == "adopt-owner":
        print("tenant:", adopt_owner(args.subject, args.name, args.tenant))
    else:
        print("memberships changed:", set_revoked(args.subject, args.command == "revoke"))
