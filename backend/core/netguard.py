"""Server-side request forgery guard for tenant-supplied outbound destinations (notification webhooks).

The address that is validated is the address that is connected to: the name is resolved once, every answer must be public,
and the TCP connection goes to that literal address while TLS still verifies the certificate against the host name. A DNS
answer that changes after the check (rebinding) therefore cannot redirect the request.
"""
import ipaddress
import os
import socket
import ssl
from urllib.parse import urlsplit

PORT = 443
# IPv6 prefixes that embed or translate to an IPv4 destination.
_NAT64 = (ipaddress.ip_network("64:ff9b::/96"), ipaddress.ip_network("64:ff9b:1::/48"))


class UnsafeDestination(ValueError):
    pass


def resolve(host, port):
    return [info[4][0] for info in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)]


def allowed_hosts():
    return {h.strip().lower() for h in os.getenv("REGEN_WEBHOOK_ALLOWED_HOSTS", "").split(",") if h.strip()}


def public(address):
    """True only for a globally routable unicast address, including any IPv4 address embedded in an IPv6 one."""
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return False
    if ip.version == 6:
        if ip.scope_id is not None:
            return False
        embedded = ip.ipv4_mapped or ip.sixtofour or (ip.teredo[1] if ip.teredo else None)
        if embedded is None and any(ip in net for net in _NAT64):
            embedded = ipaddress.ip_address(int(ip) & 0xFFFFFFFF)
        if embedded is not None:
            return public(str(embedded))
        if ip.is_site_local:
            return False
    return ip.is_global and not (ip.is_multicast or ip.is_reserved or ip.is_unspecified or ip.is_loopback or ip.is_link_local)


def _parse(url):
    if not isinstance(url, str) or len(url) > 500 or any(c.isspace() or ord(c) < 32 for c in url) or "\\" in url:
        raise UnsafeDestination("Invalid destination URL.")
    try:
        parts = urlsplit(url)
        host, port = (parts.hostname or "").lower(), parts.port or 443
    except ValueError:
        raise UnsafeDestination("Invalid destination URL.")
    if parts.scheme != "https" or not host or parts.username or parts.password or parts.fragment:
        raise UnsafeDestination("Destination must be an HTTPS URL without credentials.")
    if port != 443:
        raise UnsafeDestination("Destination must use the standard HTTPS port.")
    if host.rstrip(".").endswith((".local", ".localhost", ".internal", ".onion")) or host.rstrip(".") == "localhost" or "%" in host:
        raise UnsafeDestination("Destination host is not public.")
    allow = allowed_hosts()
    if allow and host not in allow:
        raise UnsafeDestination("Destination host is not on the configured allow-list.")
    return parts, host


def validated_addresses(url, lookup=None):
    """(parsed URL, host, addresses). Raises unless the URL is acceptable and every resolved address is public."""
    parts, host = _parse(url)
    try:
        addresses = [host] if _is_ip(host) else (lookup or resolve)(host, 443)
    except (OSError, UnicodeError):
        raise UnsafeDestination("Destination host cannot be resolved.")
    if not addresses or not all(public(a) for a in addresses):
        raise UnsafeDestination("Destination resolves to a non-public address.")
    return parts, host, list(dict.fromkeys(addresses))


def check_outbound_url(url, lookup=None):
    """Return the validated URL or raise UnsafeDestination."""
    validated_addresses(url, lookup)
    return url


def tls_context():
    return ssl.create_default_context()           # certificate and host-name verification are always on


def post(url, content, headers, timeout=8.0, connect_timeout=3.0):
    """POST to a validated destination by its pinned address. Redirects are never followed; environment proxies are ignored."""
    import httpx
    parts, host, addresses = validated_addresses(url)
    path = (parts.path or "/") + ("?" + parts.query if parts.query else "")
    authority = "[%s]" % host if ":" in host else host
    failure = None
    with httpx.Client(timeout=httpx.Timeout(timeout, connect=connect_timeout), follow_redirects=False, trust_env=False,
                      verify=tls_context()) as client:
        for address in addresses[:4]:
            target = "https://%s:%d%s" % ("[%s]" % address if ":" in address else address, PORT, path)
            try:
                return client.post(target, content=content, headers={**headers, "Host": authority},
                                   extensions={"sni_hostname": host})
            except httpx.ConnectError as error:      # nothing was sent: the next validated address may be tried
                failure = error
    raise failure


def _is_ip(value):
    try:
        ipaddress.ip_address(value)
        return True
    except ValueError:
        return False
