"""Python 3.12+: the local Lead desk dashboard."""
from __future__ import annotations

import argparse
import ipaddress
import json
import secrets
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import lead_generator

WEB = Path(__file__).resolve().parent / "web"
MAX_BODY = 4096
STATIC = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/favicon.svg": ("favicon.svg", "image/svg+xml"),
}


def _normalize_host(host: str) -> str:
    value = str(host or "").strip().rstrip(".").casefold()
    if not value:
        raise ValueError("Missing hostname")
    try:
        address = ipaddress.ip_address(value)
    except ValueError:
        return value
    if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped:
        return str(address.ipv4_mapped)
    return address.compressed


def _is_loopback_host(host: str) -> bool:
    try:
        normalized = _normalize_host(host)
        return normalized == "localhost" or ipaddress.ip_address(normalized).is_loopback
    except ValueError:
        return False


def _authority(value: str, default_port: int) -> tuple[str, int]:
    try:
        parsed = urlsplit("//" + str(value or ""))
        host = parsed.hostname
        port = parsed.port if parsed.port is not None else default_port
    except ValueError:
        raise ValueError("Invalid authority") from None
    if (not host or parsed.username is not None or parsed.password is not None
            or parsed.path or parsed.query or parsed.fragment):
        raise ValueError("Invalid authority")
    return _normalize_host(host), port
