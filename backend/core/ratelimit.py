"""Rate limiting that works behind a reverse proxy and across API processes.

Two layers:
* `limiter` (slowapi): a coarse per-process flood guard per client address.
* `shared_hit`: limits shared by every process and replica through the database, separately for authenticated users,
  authenticated devices, unauthenticated clients and expensive endpoints. To keep the database out of the request path a
  process leases a block of the allowance at a time and spends it locally, and remembers an exhausted key until its window
  ends, so a flood costs no further queries. Unused leases make the limit stricter, never looser.

Client addresses: X-Forwarded-For is honoured only when the direct peer is a configured proxy (REGEN_TRUSTED_PROXIES,
loopback only by default), and is read from the right, so a client cannot choose its own key.
"""
import hashlib
import ipaddress
import logging
import os
import threading
import time

from fastapi import HTTPException
from slowapi import Limiter
from sqlalchemy import Column, Float, Integer, String, case, delete
from sqlalchemy.orm import Session

from core.database import Base, engine

_DEFAULT_TRUSTED = "127.0.0.0/8,::1/128"
DEFAULT_LIMIT = os.getenv("REGEN_RATE_LIMIT", "1200/minute")
DEVICE_IP_LIMIT = os.getenv("REGEN_DEVICE_IP_RATE_LIMIT", "6000/minute")
WINDOW = 60.0
log = logging.getLogger("regen.ratelimit")


def _networks():
    raw = os.getenv("REGEN_TRUSTED_PROXIES") or _DEFAULT_TRUSTED
    return [ipaddress.ip_network(part.strip(), strict=False) for part in raw.split(",") if part.strip()]


def _trusted(address, networks):
    return any(address in network for network in networks)


def client_ip(request):
    peer = request.client.host if request.client else "unknown"
    try:
        address = ipaddress.ip_address(peer)
    except ValueError:
        return peer
    networks = _networks()
    if not _trusted(address, networks):
        return peer
    header = ",".join(request.headers.getlist("x-forwarded-for")) if hasattr(request.headers, "getlist") else request.headers.get("x-forwarded-for", "")
    hops = [hop.strip() for hop in header.split(",") if hop.strip()][-10:]
    for hop in reversed(hops):
        try:
            candidate = ipaddress.ip_address(hop)
        except ValueError:
            return peer
        if not _trusted(candidate, networks):
            return str(candidate)
    return hops[0] if hops else peer


def is_secure(scope):
    """True for an HTTPS request, including one terminated at a configured proxy that says so in X-Forwarded-Proto."""
    if scope.get("scheme") == "https":
        return True
    peer = (scope.get("client") or ("", 0))[0]
    try:
        if not _trusted(ipaddress.ip_address(peer), _networks()):
            return False
    except ValueError:
        return False
    values = [value for name, value in scope.get("headers", []) if name == b"x-forwarded-proto"]
    return bool(values) and values[-1].decode("latin-1").split(",")[-1].strip().lower() == "https"


def make_limiter():
    return Limiter(key_func=client_ip, config_filename=os.devnull if os.path.isfile(".env") else None, default_limits=[DEFAULT_LIMIT])


limiter = make_limiter()


# ------------------------------------------------------------------------------------------- shared limits
class RateBucket(Base):
    __tablename__ = "rate_buckets"
    key = Column(String(80), primary_key=True)
    window_start = Column(Float, nullable=False)
    used = Column(Integer, nullable=False)


_state = {}               # key -> [window_end, leased units left, exhausted, limit]
_lock = threading.Lock()


def allowance(name, default):
    return int(os.getenv(name) or default)


def _key(kind, identity):
    return "%s:%s" % (kind, hashlib.sha256(identity.encode()).hexdigest()[:48])


def take_local(kind, identity, limit, cost=1):
    """Spend from the leased block without touching the database. False when the shared store must be consulted."""
    now = time.time()
    with _lock:
        entry = _state.get(_key(kind, identity))
        if entry and entry[0] > now and entry[3] == limit and entry[1] >= cost:
            entry[1] -= cost
            return True
    return False


def _claim(key, chunk, now):
    """Atomically add `chunk` to the shared window of `key`; returns (used after the addition, window start)."""
    if engine.dialect.name == "postgresql":
        from sqlalchemy.dialects.postgresql import insert
    else:
        from sqlalchemy.dialects.sqlite import insert
    expired = RateBucket.window_start <= now - WINDOW
    statement = insert(RateBucket).values(key=key, window_start=now, used=chunk).on_conflict_do_update(
        index_elements=["key"], set_=dict(used=case((expired, chunk), else_=RateBucket.used + chunk),
                                          window_start=case((expired, now), else_=RateBucket.window_start))
    ).returning(RateBucket.used, RateBucket.window_start)
    with Session(engine) as db:
        row = db.execute(statement).one()
        db.commit()
    return row


def shared_hit(kind, identity, limit, cost=1):
    """Count `cost` against the shared allowance of (kind, identity) per minute; raise 429 when it is exhausted."""
    if take_local(kind, identity, limit, cost):
        return
    key, now = _key(kind, identity), time.time()
    with _lock:
        entry = _state.get(key)
        if entry and entry[0] <= now:
            entry = None
        if entry and entry[2] and entry[3] == limit:
            raise _too_many(entry[0] - now)
        leased = entry[1] if entry and entry[3] == limit else 0
    chunk = max(cost - leased, limit // 20, 1)
    try:
        used, start = _claim(key, chunk, now)
    except Exception:                 # storage unavailable: keep limiting in this process rather than fail open
        log.warning("Shared rate limit store unavailable; applying a per-process limit.")
        with _lock:
            fallback = _state.get(("local", key))
            if not fallback or fallback[0] <= now:
                fallback = _state[("local", key)] = [now + WINDOW, 0]
            fallback[1] += cost
            if fallback[1] > limit:
                raise _too_many(fallback[0] - now)
        return
    granted = max(0, chunk - max(0, used - limit))
    with _lock:
        # Requests that refill together each claimed a block: add to what the others already stored for this window.
        current = _state.get(key)
        if current and current[0] == start + WINDOW and current[3] == limit:
            granted += current[1]
        if len(_state) > 20000:
            for old in [k for k, v in _state.items() if v[0] <= now]:
                del _state[old]
        allowed = granted >= cost
        _state[key] = [start + WINDOW, granted - cost if allowed else granted, used >= limit and granted - (cost if allowed else 0) <= 0, limit]
    if not allowed:
        raise _too_many(start + WINDOW - now)


def _too_many(seconds):
    return HTTPException(429, "Rate limit exceeded.", headers={"Retry-After": str(max(1, int(seconds + 0.999)))})


def purge_stale(older_than=3600):
    with Session(engine) as db:
        db.execute(delete(RateBucket).where(RateBucket.window_start < time.time() - older_than))
        db.commit()


def enforced():
    return bool(limiter.enabled)
