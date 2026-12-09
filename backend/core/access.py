"""Server-side access revocation for background work.

Identity comes from the identity provider's signed token, which carries a member's role and sites until it expires. A job a member
queued can outlive that token, so the server keeps its own record of withdrawn access and every background job asks it again:
before it starts, before each investigation step is committed and before a report is stored.

A revocation names one subject, either for the whole organization or for one site. It stops
- jobs that member queued before the revocation, even if it is lifted later (they must be queued again), and
- jobs queued while it is in force.
It does not touch system monitoring: schedules, runs and alerts have no initiating member and are authorized by the organization's
own configuration, not by any member's access. This record does not end a member's interactive session; that follows the token's
expiry, so keep tokens short-lived and withdraw the member in the identity provider as well.
"""
import secrets
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from typing import Annotated
from sqlalchemy import Column, DateTime, Index, String, or_, select
from sqlalchemy.orm import Session

from core.auth import Member, require_member
from core.database import Base, engine, log_access

router = APIRouter(prefix="/v1", tags=["Access"])


def _now():
    return datetime.now(timezone.utc)


class AccessRevocation(Base):
    __tablename__ = "access_revocations"
    __table_args__ = (Index("ix_access_revocation_subject", "tenant", "subject"),)
    id = Column(String(32), primary_key=True)
    tenant = Column(String(128), nullable=False)
    subject = Column(String(256), nullable=False)
    site_id = Column(String(32))                     # None: the whole organization
    reason = Column(String(200), nullable=False)
    revoked_by = Column(String(256), nullable=False)
    revoked_at = Column(DateTime(timezone=True), nullable=False, default=_now)
    lifted_at = Column(DateTime(timezone=True))


class AccessRevoked(Exception):
    """Raised inside background work when its initiating member no longer has access."""


def _aware(value):
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def is_revoked(db, tenant, subject, site_id=None, queued_at=None):
    """True when `subject` may no longer run background work for `site_id` (None: work that belongs to no site).
    `queued_at` is when the work was requested; a lifted revocation still stops work queued before it. A lookup error propagates:
    callers must not run the work when this cannot be answered."""
    queued_at = _aware(queued_at) if queued_at else None
    where = [AccessRevocation.tenant == tenant, AccessRevocation.subject == subject]
    scope = AccessRevocation.site_id.is_(None) if site_id is None else or_(AccessRevocation.site_id.is_(None), AccessRevocation.site_id == site_id)
    rows = db.execute(select(AccessRevocation.revoked_at, AccessRevocation.lifted_at).where(*where, scope)).all()
    return any(lifted is None or (queued_at is not None and queued_at <= _aware(revoked)) for revoked, lifted in rows)


def ensure_active(db, tenant, subject, site_id=None, queued_at=None):
    if is_revoked(db, tenant, subject, site_id, queued_at):
        raise AccessRevoked()


# --------------------------------------------------------------------------------- administration
Subject = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=256)]
Reason = Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=200)]


class RevocationInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    subject: Subject
    site_id: Annotated[str, StringConstraints(min_length=1, max_length=32)] | None = Field(default=None, description="Omit for the whole organization")
    reason: Reason


def _admin(member):
    if member.role != "admin" or member.sites is not None:
        raise HTTPException(403, "Organization-wide administrator required.")


def _view(row):
    return dict(id=row.id, subject=row.subject, site_id=row.site_id, reason=row.reason, revoked_by=row.revoked_by,
                revoked_at=_aware(row.revoked_at).isoformat(), lifted_at=_aware(row.lifted_at).isoformat() if row.lifted_at else None)


@router.post("/access-revocations", status_code=201)
def revoke_access(body: RevocationInput, member: Member = Depends(require_member)):
    """Withdraw a member's right to have background work run for them; takes effect at the next check of each job."""
    _admin(member)
    with Session(engine) as db:
        if body.site_id:
            from core.facility import Site
            if db.scalar(select(Site.id).where(Site.id == body.site_id, Site.tenant == member.tenant)) is None:
                raise HTTPException(404, "Facility unavailable.")
        row = AccessRevocation(id=secrets.token_hex(16), tenant=member.tenant, subject=body.subject, site_id=body.site_id,
                               reason=body.reason, revoked_by=member.subject)
        db.add(row)
        db.commit()
        view = _view(row)
    log_access(member.tenant, member.subject, "access_revoked")
    return view


@router.get("/access-revocations")
def list_revocations(member: Member = Depends(require_member)):
    _admin(member)
    with Session(engine) as db:
        rows = db.scalars(select(AccessRevocation).where(AccessRevocation.tenant == member.tenant)
                          .order_by(AccessRevocation.revoked_at.desc()).limit(500)).all()
        return dict(revocations=[_view(r) for r in rows])


@router.post("/access-revocations/{revocation_id}/lift")
def lift_revocation(revocation_id: str, member: Member = Depends(require_member)):
    """Allow the member's new background work again. Work they queued before the revocation stays stopped."""
    _admin(member)
    with Session(engine) as db:
        row = db.scalar(select(AccessRevocation).where(AccessRevocation.id == revocation_id, AccessRevocation.tenant == member.tenant))
        if row is None:
            raise HTTPException(404, "Revocation unavailable.")
        if row.lifted_at is None:
            row.lifted_at = _now()
            db.commit()
        view = _view(row)
    log_access(member.tenant, member.subject, "access_restored")
    return view
