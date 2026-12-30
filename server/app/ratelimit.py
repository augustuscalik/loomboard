"""Rate limit: per address, in memory. Against brute force and overload on an installation open to the internet.

The app runs as a single process, so the counters live in memory. The address is the client address reported by the reverse proxy (Caddy or Cloudflare).
"""
import ipaddress
import time

WINDOW = 60
# bucket -> max requests per window
LIMITS = {"hepsi": 1500, "giris": 20, "girissiz": 90, "soket": 40}
_seen: dict[tuple, list] = {}
_swept = 0.0


def who(host: str | None) -> str:
    """In IPv6 a /64 counts as one address: a home or a phone can use billions of addresses."""
    try:
        ip = ipaddress.ip_address(host or "")
    except ValueError:
        return host or "?"
    return str(ipaddress.ip_network(f"{ip}/64", strict=False).network_address) if ip.version == 6 else str(ip)


def addr(conn) -> str | None:
    """Client address. Behind Cloudflare Tunnel the real address is in the CF-Connecting-IP header (Cloudflare writes it itself on every request);
    for requests coming directly through Caddy, Caddy strips this header, so it cannot be forged from outside."""
    return conn.headers.get("cf-connecting-ip") or (conn.client.host if conn.client else None)


def hit(host: str | None, bucket: str, now: float | None = None) -> bool:
    """Counts; returns False if the limit is exceeded."""
    global _swept
    now = time.monotonic() if now is None else now
    if now - _swept > WINDOW:  # drop old counters
        for k in [k for k, v in _seen.items() if now - v[0] > WINDOW]:
            del _seen[k]
        _swept = now
    v = _seen.setdefault((who(host), bucket), [now, 0])
    if now - v[0] > WINDOW:
        v[0], v[1] = now, 0
    v[1] += 1
    return v[1] <= LIMITS[bucket]


def over(host: str | None, bucket: str) -> bool:
    """Checks without counting: has this address exceeded the limit in this bucket."""
    v = _seen.get((who(host), bucket))
    return bool(v) and time.monotonic() - v[0] <= WINDOW and v[1] >= LIMITS[bucket]
