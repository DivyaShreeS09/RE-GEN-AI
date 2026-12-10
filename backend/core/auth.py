"""Validate issuer-signed access tokens against a pinned public signing certificate."""
import os
import time
from dataclasses import dataclass
from pathlib import Path

from fastapi import HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from google.auth import jwt


@dataclass(frozen=True)
class Member:
    tenant: str
    subject: str
    role: str
    sites: tuple | None = None   # None: explicit organization-wide access (claim "*"); otherwise only these site ids

    @property
    def own_only(self):
        """For records that belong to no site: None sees all (organization-wide), otherwise only this subject's records."""
        return None if self.sites is None else self.subject

    def can(self, site_id):
        return self.sites is None or site_id in self.sites

    def scope(self, column):
        """SQL condition restricting rows to the member's sites; a tenant-wide member gets no extra restriction."""
        from sqlalchemy import true
        return true() if self.sites is None else column.in_(self.sites)


def require_org_wide(member):
    """Records and settings that no single site owns."""
    if member.sites is not None:
        raise HTTPException(403, "Organization-wide access required.")


def validate_production_identity():
    from urllib.parse import urlsplit
    issuer = os.getenv("REGEN_AUTH_ISSUER", "")
    origins = [o.strip() for o in os.getenv("ALLOWED_ORIGINS", "").split(",")]
    if (not all(urlsplit(url).scheme == "https" and urlsplit(url).hostname for url in [issuer, *origins])
            or not os.getenv("REGEN_AUTH_AUDIENCE") or not Path(os.getenv("REGEN_AUTH_CERT_FILE", "")).is_file()
            or os.getenv("REGEN_DEV_IDENTITY") == "1"):
        raise RuntimeError("Production requires configured HTTPS origins, issuer, audience and signing certificate.")


async def _shared(kind, identity, limit):
    """Apply a shared per-minute limit; only a lease refill leaves the event loop for the database."""
    from core import ratelimit
    if ratelimit.enforced() and not ratelimit.take_local(kind, identity, limit):
        await run_in_threadpool(ratelimit.shared_hit, kind, identity, limit)


async def expensive_member(request: Request) -> Member:
    """Member authentication plus the tighter shared limit of expensive analysis, report and export endpoints."""
    from core import ratelimit
    member = await require_member(request)
    await _shared("expensive", member.tenant + "\n" + member.subject, ratelimit.allowance("REGEN_EXPENSIVE_PER_MIN", 60))
    return member


PUBLIC_TENANT = "__public__"   # reserved: owns no records, so anonymous analysis can reach no facility or tenant data


async def public_or_member(request: Request) -> Member:
    """Public analysis endpoints: no credential means the anonymous public member (viewer, no sites, no tenant records,
    no cloud AI). A valid credential still resolves to its own member; an invalid or expired one is treated as anonymous
    instead of blocking a public page. Other roles and facility routes keep using require_member."""
    if not request.headers.get("Authorization"):
        return Member(PUBLIC_TENANT, "anonymous", "viewer", ())
    try:
        return await require_member(request)
    except HTTPException as exc:
        if exc.status_code != 401:
            raise
        return Member(PUBLIC_TENANT, "anonymous", "viewer", ())


def _bearer(request):
    scheme, _, token = request.headers.get("Authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not 0 < len(token) <= 16000:
        raise HTTPException(401, "Authentication required.")
    return token


def _verified_claims(token):
    """The signed claims of a token issued by the configured provider. ValueError when the token is not acceptable."""
    issuer = os.getenv("REGEN_AUTH_ISSUER")
    audience = os.getenv("REGEN_AUTH_AUDIENCE")
    cert_file = os.getenv("REGEN_AUTH_CERT_FILE")
    if not all((issuer, audience, cert_file)):
        raise HTTPException(503, "Identity provider unavailable.")
    try:
        cert = Path(cert_file).read_bytes()
    except OSError:
        raise HTTPException(503, "Signing certificate unavailable.")
    # Only asymmetric algorithms, and only against the pinned public key: the key type must match the algorithm.
    if jwt.decode_header(token).get("alg") not in ("RS256", "ES256"):
        raise ValueError()
    claims = jwt.decode(token, certs=cert, audience=audience)
    if claims["iss"] != issuer or claims.get("nbf", 0) > time.time():
        raise ValueError()
    return claims


@dataclass(frozen=True)
class Identity:
    """A verified person with no organization claim: enough to create an organization, nothing more."""
    subject: str
    email: str


async def require_identity(request: Request) -> Identity:
    """A valid token whose email the identity provider has verified. Grants no access to any organization's records."""
    token = _bearer(request)
    try:
        claims = _verified_claims(token)
        subject, email, metadata = claims["sub"], claims["email"], claims["app_metadata"]
        if not all(isinstance(x, str) and 0 < len(x) <= 128 for x in (subject, email)) or not isinstance(metadata, dict):
            raise ValueError()
    except (TypeError, ValueError, KeyError, AttributeError):
        from core import ratelimit
        await _shared("anon", ratelimit.client_ip(request), ratelimit.allowance("REGEN_ANON_REQUESTS_PER_MIN", 120))
        raise HTTPException(401, "Invalid access token.")
    # The token hook derives this from the identity provider's own record; a user cannot write it (it is not user metadata).
    if metadata.get("regen_email_verified") is not True:
        raise HTTPException(403, "A verified email address is required.")
    return Identity(subject, email)


async def require_member(request: Request) -> Member:
    if hasattr(request.state, "member"):
        return request.state.member
    token = _bearer(request)
    try:
        claims = _verified_claims(token)
        metadata = claims["app_metadata"]
        # Fail closed: organization-wide access is the explicit string "*"; a missing claim grants no site at all.
        scoped = metadata.get("regen_sites", [])
        if scoped != "*" and not (isinstance(scoped, list) and len(scoped) <= 200 and all(isinstance(x, str) and 0 < len(x) <= 32 for x in scoped)):
            raise ValueError()
        member = Member(metadata["tenant_id"], claims["sub"], metadata["regen_role"], None if scoped == "*" else tuple(scoped))
        if not all(isinstance(x, str) and 0 < len(x) <= 128 for x in (member.tenant, member.subject)):
            raise ValueError()
    except (TypeError, ValueError, KeyError, AttributeError):
        from core import ratelimit
        await _shared("anon", ratelimit.client_ip(request), ratelimit.allowance("REGEN_ANON_REQUESTS_PER_MIN", 120))
        raise HTTPException(401, "Invalid access token.")
    if member.role not in ("viewer", "staff", "admin"):
        raise HTTPException(403, "Facility membership required.")
    if member.sites == ():
        raise HTTPException(403, "No facility access is granted to this account.")
    if os.getenv("REGEN_MEMBERSHIP_SOURCE") == "database":
        # Database membership is authoritative: the token must come from the membership hook, and the membership must still be active.
        if metadata.get("regen_source") != "membership":
            raise HTTPException(401, "Invalid access token.")
        from core import onboarding
        if not await run_in_threadpool(onboarding.membership_active, member.tenant, member.subject):
            raise HTTPException(403, "Facility membership required.")
    if request.method not in ("GET", "HEAD") and member.role == "viewer":
        raise HTTPException(403, "Facility staff role required.")
    from core import ratelimit
    await _shared("user", member.tenant + "\n" + member.subject, ratelimit.allowance("REGEN_USER_REQUESTS_PER_MIN", 600))
    from core.ai_client import _tenant
    request.state.member = member
    _tenant.set(member.tenant)
    return member
