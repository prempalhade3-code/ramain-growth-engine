"""URL safety (SSRF protection) and CSV formula injection sanitization helpers."""

import ipaddress
import socket
from typing import Any
from urllib.parse import urlparse


NAT64_WELL_KNOWN_PREFIX = ipaddress.IPv6Network("64:ff9b::/96")


def _is_unsafe_ip(ip_str: str) -> bool:
    try:
        ip = ipaddress.ip_address(ip_str)
    except ValueError:
        return True
    # Unwrap IPv4-mapped IPv6 (::ffff:a.b.c.d) and NAT64 well-known prefix (64:ff9b::/96)
    if isinstance(ip, ipaddress.IPv6Address):
        if ip.ipv4_mapped is not None:
            ip = ip.ipv4_mapped
        elif ip in NAT64_WELL_KNOWN_PREFIX:
            ip = ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF)
    return (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    )


def validate_public_http_url(raw_url: str, *, allow_localhost: bool = False) -> str:
    """Validate that a URL uses http/https and does not resolve to internal/metadata IPs."""
    cleaned = (raw_url or "").strip()
    parsed = urlparse(cleaned)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ValueError(f"Only valid http:// or https:// URLs are permitted (got '{raw_url}')")

    host = parsed.hostname.lower().strip()
    if host in {"localhost", "127.0.0.1", "::1"}:
        if allow_localhost:
            return cleaned
        raise ValueError(f"Localhost/loopback URLs are not permitted: '{raw_url}'")

    # Reject literal metadata/private IPs directly
    try:
        ipaddress.ip_address(host)
        if _is_unsafe_ip(host):
            raise ValueError(f"Private or metadata IP addresses are not permitted: '{raw_url}'")
        return cleaned
    except ValueError as exc:
        if "not permitted" in str(exc):
            raise

    # Resolve DNS best-effort when running against real hosts; allow unresolvable .example/.test domains?
    # Note: In crawler runtime, callers handle resolution failures; here we block anything resolving to private IPs.
    try:
        infos = socket.getaddrinfo(host, parsed.port or (443 if parsed.scheme == "https" else 80), proto=socket.IPPROTO_TCP)
        for info in infos:
            addr = info[4][0]
            if _is_unsafe_ip(addr):
                raise ValueError(f"Host '{host}' resolves to a restricted internal IP address")
    except socket.gaierror:
        # Host does not resolve in DNS (e.g., offline unit tests or dead domain); httpx will handle safely.
        pass

    return cleaned


def sanitize_csv_cell(value: Any) -> Any:
    """Prevent CSV formula injection in spreadsheet tools (Excel/Sheets)."""
    if not isinstance(value, str):
        return value
    if value and value[0] in ("=", "+", "-", "@", "\t", "\r"):
        return f"'{value}"
    return value
