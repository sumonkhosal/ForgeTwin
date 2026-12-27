"""Declarative HTTP route registry and shared endpoint helpers for ForgeTwin API."""
from __future__ import annotations

from collections.abc import Callable
from typing import Any

DEFAULT_MAX_BODY_BYTES = 16_384


class RouteRegistry:
    """Maps exact GET and POST API paths to domain handlers with per-endpoint payload limits."""

    def __init__(self) -> None:
        self.get_routes: dict[str, Callable[[Any, dict[str, list[str]]], None]] = {}
        self.post_routes: dict[str, Callable[[Any, dict[str, Any]], None]] = {}
        self._post_limits: dict[str, int] = {}
        self._prefix_limits: list[tuple[str, int]] = []

    def get(self, path: str) -> Callable:
        def decorator(fn: Callable[[Any, dict[str, list[str]]], None]):
            if path in self.get_routes:
                raise ValueError(f"Duplicate GET route: {path}")
            self.get_routes[path] = fn
            return fn

        return decorator

    def post(self, path: str, *, max_bytes: int | None = None) -> Callable:
        def decorator(fn: Callable[[Any, dict[str, Any]], None]):
            if path in self.post_routes:
                raise ValueError(f"Duplicate POST route: {path}")
            self.post_routes[path] = fn
            if max_bytes is not None:
                self._post_limits[path] = max_bytes
            return fn

        return decorator

    def set_prefix_limit(self, prefix: str, max_bytes: int) -> None:
        self._prefix_limits.append((prefix, max_bytes))

    def max_body_bytes(self, path: str) -> int:
        if path in self._post_limits:
            return self._post_limits[path]
        for prefix, limit in self._prefix_limits:
            if path.startswith(prefix):
                return limit
        return DEFAULT_MAX_BODY_BYTES

    def describe(self) -> dict[str, list[str]]:
        return {
            "GET": sorted(self.get_routes),
            "POST": sorted(self.post_routes),
        }


def with_network_lock(handler: Any, fn: Callable[[], Any]) -> None:
    """Serialize heavy multi-plant simulations and return HTTP 409 if already running."""
    lock = handler.server.multiplant_run_lock
    if not lock.acquire(blocking=False):
        handler._error("Another network simulation is running", 409)
        return
    try:
        result = fn()
        if result is not None:
            handler._json(result)
    finally:
        lock.release()
