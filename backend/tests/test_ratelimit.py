"""Audit regression: rate limit keys must be real clients, not the reverse proxy, and must not be spoofable."""
from types import SimpleNamespace

import pytest

from core.ratelimit import client_ip

PROXIES = "172.18.0.5,172.18.0.3,10.0.0.2,10.1.1.1"


@pytest.fixture(autouse=True)
def configured_proxies(monkeypatch):
    monkeypatch.setenv("REGEN_TRUSTED_PROXIES", PROXIES)


def test_private_network_clients_are_not_trusted_unless_configured(monkeypatch):
    from core.ratelimit import is_secure
    monkeypatch.delenv("REGEN_TRUSTED_PROXIES")
    for peer in ("10.0.0.2", "172.18.0.5", "192.168.1.4", "fc00::5"):
        assert client_ip(req(peer, "198.51.100.7")) == peer
        assert not is_secure(scope(peer, proto="https"))
    assert client_ip(req("127.0.0.1", "198.51.100.7")) == "198.51.100.7"          # loopback is the only default proxy
    monkeypatch.setenv("REGEN_TRUSTED_PROXIES", "172.30.77.10/32")
    assert client_ip(req("172.30.77.11", "1.2.3.4")) == "172.30.77.11"            # a neighbour of the proxy forges nothing


def test_a_forged_protocol_hop_does_not_override_the_proxys_own():
    from core.ratelimit import is_secure
    forged = {"client": ("10.0.0.2", 1), "scheme": "http", "headers": [(b"x-forwarded-proto", b"https, http")]}
    twice = {"client": ("10.0.0.2", 1), "scheme": "http", "headers": [(b"x-forwarded-proto", b"https"), (b"x-forwarded-proto", b"http")]}
    assert not is_secure(forged) and not is_secure(twice)


def req(peer, xff=None):
    headers = {"x-forwarded-for": xff} if xff is not None else {}
    return SimpleNamespace(client=SimpleNamespace(host=peer), headers=headers)


def test_direct_public_peer_ignores_forwarded_header():
    assert client_ip(req("203.0.113.9", "1.2.3.4")) == "203.0.113.9"


def test_trusted_proxy_peer_uses_forwarded_client():
    assert client_ip(req("172.18.0.5", "198.51.100.7")) == "198.51.100.7"


def test_client_cannot_pick_its_own_key_by_prepending_hops():
    # The proxy appended the real address on the right; anything the client wrote stays to the left.
    assert client_ip(req("10.0.0.2", "1.1.1.1, 2.2.2.2, 198.51.100.7")) == "198.51.100.7"


def test_internal_hops_are_skipped():
    assert client_ip(req("10.0.0.2", "198.51.100.7, 10.1.1.1")) == "198.51.100.7"


def test_malformed_chain_falls_back_to_peer():
    assert client_ip(req("10.0.0.2", "not-an-ip")) == "10.0.0.2"
    assert client_ip(req("10.0.0.2")) == "10.0.0.2"


def test_two_clients_behind_one_proxy_get_distinct_keys():
    assert client_ip(req("10.0.0.2", "198.51.100.1")) != client_ip(req("10.0.0.2", "198.51.100.2"))


def scope(peer, scheme="http", proto=None):
    headers = [(b"x-forwarded-proto", proto.encode())] if proto else []
    return {"client": (peer, 1), "scheme": scheme, "headers": headers}


def test_https_is_accepted_from_a_trusted_proxy_only():
    from core.ratelimit import is_secure
    assert is_secure(scope("172.18.0.3", proto="https"))
    assert not is_secure(scope("172.18.0.3", proto="http"))
    assert not is_secure(scope("172.18.0.3"))
    assert not is_secure(scope("203.0.113.9", proto="https"))          # a direct client cannot claim HTTPS
    assert is_secure(scope("203.0.113.9", scheme="https"))


def test_requests_refilling_a_lease_together_do_not_lose_the_allowance(monkeypatch):
    """A browser sends several requests at once. Each claims a block; every claimed unit must remain usable."""
    import threading
    from uuid import uuid4
    from fastapi import HTTPException
    from core import ratelimit
    from core.schema import upgrade

    upgrade()
    real, together = ratelimit._claim, threading.Barrier(5, timeout=10)
    waiting = threading.local()

    def claim_at_once(key, chunk, now):
        row = real(key, chunk, now)
        if getattr(waiting, "burst", False):
            waiting.burst = False
            together.wait()
        return row

    monkeypatch.setattr(ratelimit, "_claim", claim_at_once)
    identity, allowed, limit = uuid4().hex, [], 100

    def hit(burst=False):
        waiting.burst = burst
        try:
            ratelimit.shared_hit("user", identity, limit)
            allowed.append(1)
        except HTTPException as error:
            assert error.status_code == 429

    threads = [threading.Thread(target=hit, args=(True,)) for _ in range(5)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    for _ in range(limit + 20):
        hit()
    assert len(allowed) == limit
