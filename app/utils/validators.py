import asyncio
import ipaddress
import socket
from urllib.parse import urlsplit, urlunsplit

from app.exceptions import BlockedURL, InvalidURL

_BLOCKED_HOSTS = {"localhost", "localhost.localdomain", "metadata.google.internal"}


def normalize_url(value: str) -> str:
    value = value.strip()
    if not value:
        raise InvalidURL("URL must not be empty")
    if "://" not in value:
        value = "https://" + value
    try:
        parsed = urlsplit(value)
        if parsed.scheme.lower() not in {"http", "https"} or not parsed.hostname:
            raise ValueError
        if parsed.username is not None or parsed.password is not None:
            raise ValueError("credentials")
        if parsed.port not in (None, 80, 443):
            raise ValueError("port")
        host = parsed.hostname.rstrip(".").lower()
        return urlunsplit((parsed.scheme.lower(), host + (f":{parsed.port}" if parsed.port else ""), parsed.path or "/", parsed.query, ""))
    except (ValueError, UnicodeError) as exc:
        raise InvalidURL("Only valid HTTP(S) URLs on ports 80 or 443 are accepted") from exc


def _blocked_ip(address: ipaddress._BaseAddress) -> bool:
    if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped:
        address = address.ipv4_mapped
    return (
        address.is_private or address.is_loopback or address.is_link_local or
        address.is_multicast or address.is_reserved or address.is_unspecified or
        address in ipaddress.ip_network("100.64.0.0/10") or
        str(address) == "169.254.169.254"
    )


def validate_hostname(hostname: str, port: int | None = None) -> list[str]:
    host = hostname.rstrip(".").lower()
    if host in _BLOCKED_HOSTS or host.endswith(".local") or host.endswith(".internal"):
        raise BlockedURL("The target hostname is not publicly routable")
    if port not in (None, 80, 443):
        raise InvalidURL("Only ports 80 and 443 are accepted")
    try:
        literal = ipaddress.ip_address(host)
    except ValueError:
        literal = None
    if literal is not None:
        if _blocked_ip(literal):
            raise BlockedURL("The target IP address is not publicly routable")
        return [str(literal)]
    try:
        answers = socket.getaddrinfo(host, port or 443, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise BlockedURL("The target hostname could not be resolved safely") from exc
    ips = sorted({item[4][0] for item in answers})
    if not ips or any(_blocked_ip(ipaddress.ip_address(item)) for item in ips):
        raise BlockedURL("The target hostname resolves to a blocked address")
    return ips


async def validate_url(value: str) -> str:
    normalized = normalize_url(value)
    parsed = urlsplit(normalized)
    await asyncio.to_thread(validate_hostname, parsed.hostname or "", parsed.port)
    return normalized
