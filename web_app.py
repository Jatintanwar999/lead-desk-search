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


def _same_origin_loopback(origin: str, host_header: str, expected_port: int) -> bool:
    if not origin:
        return False
    try:
        parsed = urlsplit(origin)
        if (parsed.scheme.casefold() != "http" or parsed.username is not None
                or parsed.password is not None or parsed.path or parsed.query
                or parsed.fragment or not parsed.hostname):
            return False
        origin_host = _normalize_host(parsed.hostname)
        origin_port = parsed.port if parsed.port is not None else 80
        request_host, request_port = _authority(host_header, 80)
    except ValueError:
        return False
    return (origin_host == request_host
            and origin_port == request_port == expected_port
            and _is_loopback_host(origin_host))


class LeadDeskServer(ThreadingHTTPServer):
    """One active search and one in-memory export for this local workspace."""
    def __init__(self, port: int = 8767):
        super().__init__(("127.0.0.1", port), Handler)
        self.search_lock = threading.Lock()
        self.export: tuple[str, bytes] | None = None


class Handler(BaseHTTPRequestHandler):
    server_version = "LeadDesk/1.0"

    def setup(self):
        super().setup()
        self.connection.settimeout(15)

    def log_message(self, *_args):
        # Requests can contain private search terms and download tokens.
        return

    def _send(self, content: bytes, content_type: str, status: int = 200, download: bool = False):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Content-Security-Policy", "default-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'")
        if download:
            self.send_header("Content-Disposition", 'attachment; filename="leads.csv"')
        self.end_headers()
        try:
            self.wfile.write(content)
        except (ConnectionError, OSError):
            pass

    def _json(self, payload, status: int = 200):
        self._send(json.dumps(payload, ensure_ascii=False, allow_nan=False).encode("utf-8"),
                   "application/json; charset=utf-8", status)

    def _local(self) -> bool:
        try:
            host, port = _authority(self.headers.get("Host", ""), 80)
            valid = (ipaddress.ip_address(self.client_address[0]).is_loopback
                     and _is_loopback_host(host) and port == self.server.server_port)
        except (TypeError, ValueError):
            valid = False
        if not valid:
            self._json({"error": "Use the local dashboard address."}, 403)
        return valid

    def do_GET(self):
        if not self._local():
            return
        try:
            path = urlsplit(self.path)
        except ValueError:
            self._json({"error": "Invalid request path."}, 400)
            return
        if path.path in STATIC:
            name, content_type = STATIC[path.path]
            try:
                content = (WEB / name).read_bytes()
            except OSError:
                self._json({"error": "Dashboard asset is missing."}, 500)
                return
            self._send(content, content_type)
        elif path.path == "/api/config":
            self._json({"max_results": lead_generator.MAX_RESULTS})
        elif path.path == "/api/export.csv":
            export = self.server.export
            token = parse_qs(path.query).get("result", [""])[0]
            if not export or not token.isascii() or not secrets.compare_digest(token, export[0]):
                self._json({"error": "Run a search to create a new CSV download."}, 404)
                return
            self._send(export[1], "text/csv; charset=utf-8", download=True)
        else:
            self._json({"error": "Not found."}, 404)

    def do_POST(self):
        if not self._local():
            return
        if not _same_origin_loopback(self.headers.get("Origin", ""),
                                     self.headers.get("Host", ""), self.server.server_port):
            self._json({"error": "A matching local Origin is required."}, 403)
            return
        if (self.headers.get_content_type() != "application/json"
                or self.headers.get_content_charset("utf-8").lower() != "utf-8"):
            self._json({"error": "Send JSON encoded as UTF-8."}, 415)
            return
        if self.path not in {"/api/preview", "/api/search"}:
            self._json({"error": "Not found."}, 404)
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if self.headers.get("Transfer-Encoding") or not 0 < length <= MAX_BODY:
                raise ValueError("Send a JSON request of at most 4096 bytes.")
            try:
                payload = json.loads(self.rfile.read(length).decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError, RecursionError):
                raise ValueError("Send a valid JSON object.") from None
            clean = lead_generator.validate_search(payload)
        except ValueError as exc:
            self._json({"error": str(exc)}, 400)
            return
        except TimeoutError:
            self._json({"error": "Request timed out. Try again."}, 408)
            return
        if self.path == "/api/preview":
            self._json(lead_generator.preview_search(clean))
            return
        if not self.server.search_lock.acquire(blocking=False):
            self._json({"error": "A search is already running. Wait for it to finish."}, 409)
            return
        try:
            self.server.export = None
            leads = lead_generator.search_leads(clean)
            token = secrets.token_urlsafe(24)
            self.server.export = (token, lead_generator.csv_bytes(leads))
            self._json({"leads": leads, "count": len(leads), "mode": clean["mode"],
                        "download_url": f"/api/export.csv?result={token}"})
        except ValueError as exc:
            self._json({"error": str(exc)}, 400)
        except RuntimeError as exc:
            self._json({"error": str(exc)}, 502)
        except Exception:
            self._json({"error": "Search failed. Check your local configuration and try again."}, 500)
        finally:
            self.server.search_lock.release()


def main():
    parser = argparse.ArgumentParser(description="Run Lead desk locally")
    parser.add_argument("--port", type=int, default=8767)
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("Port must be between 1 and 65535.")
    with LeadDeskServer(args.port) as server:
        print(f"Lead desk: http://127.0.0.1:{server.server_port}/", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
