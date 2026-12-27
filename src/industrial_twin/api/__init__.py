"""HTTP API transport, declarative route registry, and domain route modules."""
from __future__ import annotations

from .router import RouteRegistry
from .server import ROUTES, TwinHandler, TwinHTTPServer, build_registry
from .static_routes import CAD_MODEL_ALLOWLIST, STATIC_ROUTES

__all__ = [
    "CAD_MODEL_ALLOWLIST",
    "ROUTES",
    "RouteRegistry",
    "STATIC_ROUTES",
    "TwinHandler",
    "TwinHTTPServer",
    "build_registry",
]
