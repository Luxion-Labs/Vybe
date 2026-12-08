import ipaddress
import re
import socket
from datetime import datetime, timezone
from urllib.parse import urlparse

from backend.app.config import ValidationError


# One to four dot-separated parts, each decimal, octal (leading 0) or hex (0x): the legacy IPv4
# spellings such as 2130706433, 0x7f.1 and 0177.0.0.1 that browsers and resolvers still accept.
_NUMERIC_HOST = re.compile(r"(?:0x[0-9a-f]*|[0-9]+)(?:\.(?:0x[0-9a-f]*|[0-9]+)){0,3}", re.IGNORECASE)


def _ip_literal(hostname):
    """Return the address a host names literally, or None for a DNS name."""
    try:
        ip = ipaddress.ip_address(hostname)
    except ValueError:
        if not _NUMERIC_HOST.fullmatch(hostname):
            return None
        try:
            ip = ipaddress.IPv4Address(socket.inet_aton(hostname))
        except OSError as exc:
            raise ValidationError("url must include a valid hostname.") from exc
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        return ip.ipv4_mapped
    return ip


def normalize_url(url, max_length=2048, self_host=None):
    if not isinstance(url, str) or not url.strip():
        raise ValidationError("url is required.")

    candidate = url.strip()
    if len(candidate) > max_length:
        raise ValidationError(f"url must be at most {max_length} characters.")

    parsed = urlparse(candidate)
    if parsed.scheme not in {"http", "https"}:
        raise ValidationError("url must start with http:// or https://.")
    try:
        parsed.port  # raises ValueError for a port outside 0-65535
        # .hostname drops userinfo and IPv6 brackets and lowercases, unlike splitting netloc on ":"
        hostname = (parsed.hostname or "").rstrip(".")
    except ValueError as exc:
        raise ValidationError("url must include a valid hostname.") from exc
    if not hostname:
        raise ValidationError("url must include a valid hostname.")

    # SSRF protection: localhost and every *.localhost name resolve to loopback (RFC 6761)
    if hostname == "localhost" or hostname.endswith(".localhost"):
        raise ValidationError("url points to a restricted internal domain.")

    ip = _ip_literal(hostname)
    # not is_global covers loopback, private, link-local, unspecified, reserved and 100.64.0.0/10
    if ip is not None and (not ip.is_global or ip.is_multicast):
        raise ValidationError("url points to a restricted internal IP address.")

    # A short link to this service would redirect to itself
    if self_host and hostname == self_host.lower().rstrip("."):
        raise ValidationError("url points back to this service.")

    return candidate


def parse_expiration(expires_at):
    if expires_at in (None, ""):
        return None

    try:
        normalized = expires_at.replace("Z", "+00:00")
        parsed = datetime.fromisoformat(normalized)
    except ValueError as exc:
        raise ValidationError("expires_at must be a valid ISO 8601 datetime.") from exc

    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)

    if parsed <= datetime.now(timezone.utc):
        raise ValidationError("expires_at must be in the future.")
    return parsed
