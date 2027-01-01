"""Small pure helpers for the GL.iNet Router integration."""

from __future__ import annotations

import hashlib
from typing import Any
from urllib.parse import urlparse


def build_endpoint(host: str, *, use_ssl: bool) -> str:
    """Normalize a host or URL to the firmware JSON-RPC endpoint."""
    value = host.strip().rstrip("/")
    if "://" not in value:
        value = f"{'https' if use_ssl else 'http'}://{value}"
    parsed = urlparse(value)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError("Invalid router host")
    return f"{parsed.scheme}://{parsed.netloc}/rpc"


_HARDWARE_ID_KEYS = ("serial", "serial_number", "mac", "mac_address")


def has_hardware_id(system_info: dict[str, Any]) -> bool:
    """Tell whether the router identifies itself independently of its host."""
    return any(system_info.get(key) for key in _HARDWARE_ID_KEYS)


def router_unique_id(system_info: dict[str, Any], host: str) -> str:
    """Hash a stable router identifier before storing it as the unique ID."""
    seed = (
        system_info.get("serial")
        or system_info.get("serial_number")
        or system_info.get("mac")
        or system_info.get("mac_address")
        or host.lower()
    )
    return hashlib.sha256(str(seed).encode()).hexdigest()[:20]


def split_sms(message: str, limit: int) -> list[str]:
    """Split a long SMS body at whitespace into numbered parts within the limit."""
    if len(message) <= limit or not message.strip():
        return [message[:limit]]
    room = limit - len("(99/99) ")
    parts: list[str] = []
    rest = message.strip()
    while len(rest) > room:
        window = rest[: room + 1]
        cut = max(window.rfind(" "), window.rfind("\n"))
        if cut <= 0:
            cut = room
        parts.append(rest[:cut].rstrip())
        rest = rest[cut:].lstrip()
    if rest:
        parts.append(rest)
    if len(parts) == 1:
        return parts
    return [f"({number}/{len(parts)}) {part}" for number, part in enumerate(parts, 1)]
