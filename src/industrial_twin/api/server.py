"""Dependency-free local HTTP server and security-hardened request handler.

Remote exposure requires a bearer token and an external TLS reverse proxy.
"""
from __future__ import annotations

import hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import logging
import re
import threading
from urllib.parse import parse_qs, urlsplit

from industrial_twin.core.runtime import Runtime
from industrial_twin.core.safety_interlocks import SafetyInterlockError
from industrial_twin.enterprise.archive import Archive
from industrial_twin.enterprise.changes import ChangeStore
from industrial_twin.enterprise.multiplant_network import NetworkWorkspace as ClassicNetworkWorkspace
from industrial_twin.enterprise.plm import RevisionStore
from industrial_twin.enterprise.uav_network import NetworkWorkspace as SurveyNetworkWorkspace
from industrial_twin.robotics.oem_models import ModelStore
from industrial_twin.universal.library import EquipmentLibrary

from .router import RouteRegistry
from .routes_analytics import register as register_analytics
from .routes_cam import register as register_cam
from .routes_core import register as register_core
from .routes_enterprise import register as register_enterprise
from .routes_robotics import register as register_robotics
from .routes_universal import register as register_universal
from .static_routes import serve_static

LOG = logging.getLogger("industrial_twin")


def build_registry() -> RouteRegistry:
    """Assemble all domain HTTP routes into a single inspectable RouteRegistry."""
    registry = RouteRegistry()
    register_core(registry)
    register_universal(registry)
    register_robotics(registry)
    register_cam(registry)
    register_enterprise(registry)
    register_analytics(registry)
    return registry


ROUTES = build_registry()


class TwinHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, address, runtime: Runtime, token: str | None):
        super().__init__(address, TwinHandler)
        self.runtime = runtime
        self.cobot_models = ModelStore(runtime.store.path)
        self.multiplant = ClassicNetworkWorkspace(runtime.store.path)
        self.uav_network = SurveyNetworkWorkspace(runtime.store.path)
        self.multiplant_run_lock = threading.BoundedSemaphore(1)
        self.enterprise_archive = Archive(runtime.store)
        self.product_revisions = RevisionStore(runtime.store)
        self.engineering_configs = ChangeStore(runtime.store, self.product_revisions)
        self.equipment_library = EquipmentLibrary(runtime.store)
        self.token = token
        self.routes = ROUTES


class TwinHandler(BaseHTTPRequestHandler):
    server: TwinHTTPServer
    server_version = "ForgeTwin/3.0.0"

    def log_message(self, fmt, *args):
        LOG.info("HTTP %s %s", self.address_string(), fmt % args)

    def _headers(self, content_type: str, length: int, status: int = 200, extra: dict | None = None):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(length))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "SAMEORIGIN")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; script-src 'self'; style-src 'self'; connect-src 'self'; "
            "img-src 'self' data:; object-src 'none'; base-uri 'none'; frame-ancestors 'self'",
        )
        if extra:
            for key, value in extra.items():
                self.send_header(key, value)
        self.end_headers()

    def _json(self, item, status: int = 200):
        data = json.dumps(item, separators=(",", ":"), allow_nan=False).encode("utf-8")
        self._headers("application/json; charset=utf-8", len(data), status)
        self.wfile.write(data)

    def _error(self, message: str, status: int = 400):
        self._json({"error": message}, status=status)

    def _authorized(self) -> bool:
        if not self.server.token:
            return True
        supplied = self.headers.get("Authorization", "")
        expected = "Bearer " + self.server.token
        return hmac.compare_digest(supplied, expected)

    def _secure_context(self) -> bool:
        host = self.headers.get("Host", "")
        if not host or "\n" in host or "\r" in host:
            return False
        origin = self.headers.get("Origin")
        if origin:
            parsed = urlsplit(origin)
            if parsed.netloc != host or parsed.scheme not in {"http", "https"}:
                return False
        # Loopback Host-header mitigation; token deployments may sit behind custom hostnames.
        if not self.server.token and not re.fullmatch(
            r"(?:localhost|127\.0\.0\.1|\[::1\])(?::\d{1,5})?", host, re.I
        ):
            return False
        return True

    def _params(self) -> tuple[str, dict[str, list[str]]]:
        url = urlsplit(self.path)
        return url.path, parse_qs(url.query)

    @staticmethod
    def _num(params: dict[str, list[str]], name: str, default: int, maximum: int = 100000) -> int:
        values = params.get(name)
        if not values:
            return default
        value = int(values[0])
        if not 0 <= value <= maximum:
            raise ValueError("Query parameter out of bounds: " + name)
        return value

    def do_GET(self):
        try:
            if not self._secure_context():
                self._error("Forbidden host or origin", 403)
                return
            path, query = self._params()
            if path.startswith("/api/") and not self._authorized():
                self._error("Access token required", 401)
                return
            handler = self.server.routes.get_routes.get(path)
            if handler is not None:
                handler(self, query)
            else:
                serve_static(self, path)
        except (ValueError, TypeError) as exc:
            self._error(str(exc), 400)
        except Exception:
            LOG.exception("Unexpected error")
            self._error("Internal server error", 500)

    def do_POST(self):
        try:
            if not self._secure_context():
                self._error("Forbidden host or origin", 403)
                return
            if not self._authorized():
                self._error("Access token required", 401)
                return
            path, _ = self._params()
            length = int(self.headers.get("Content-Length", "0"))
            max_length = self.server.routes.max_body_bytes(path)
            content_type = self.headers.get("Content-Type", "").lower()
            if not 0 < length <= max_length or not content_type.startswith("application/json"):
                self._error("Expected JSON request body (size exceeds endpoint limit)", 400)
                return
            data = json.loads(self.rfile.read(length))
            if not isinstance(data, dict):
                raise ValueError("Expected JSON object")
            handler = self.server.routes.post_routes.get(path)
            if handler is not None:
                handler(self, data)
            else:
                self._error("Not found", 404)
        except SafetyInterlockError as exc:
            self._json(exc.to_dict(), 422)
        except (ValueError, TypeError, json.JSONDecodeError) as exc:
            self._error(str(exc), 400)
        except Exception:
            LOG.exception("Unexpected error")
            self._error("Internal server error", 500)
