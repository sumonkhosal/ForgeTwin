"""Small deterministic engineering modules: shortest route and threshold diagnostics."""
from __future__ import annotations
import heapq
from .catalog import ROUTE_GRAPH


def shortest_path(start: str, goal: str) -> dict:
    if start not in ROUTE_GRAPH or goal not in ROUTE_GRAPH:
        raise ValueError("Unknown waypoint")
    queue: list[tuple[float, str, list[str]]] = [(0.0, start, [start])]
    visited = set()
    while queue:
        dist, node, path = heapq.heappop(queue)
        if node in visited:
            continue
        visited.add(node)
        if node == goal:
            return {"waypoints": path, "length_m": dist, "method": "Dijkstra", "origin": "SIMULATED"}
        for neighbor, weight in sorted(ROUTE_GRAPH[node].items()):
            if neighbor not in visited:
                heapq.heappush(queue, (dist + weight, neighbor, path + [neighbor]))
    raise ValueError("No route")


def rule_based_diagnostics(snapshot: dict) -> list[dict]:
    """Advisory threshold rules for demo. NEVER controls equipment."""
    faults = snapshot["faults"]
    metrics = snapshot["metrics"]
    alerts = []
    for code, active in faults.items():
        if active:
            alerts.append({"code": code, "severity": "WARNING", "detail": "Injected synthetic fault", "advisory_only": True})
    if metrics["input_buffer"] >= metrics["input_capacity"]:
        alerts.append({"code": "INPUT_BUFFER_FULL", "severity": "INFO", "detail": "Input buffer at capacity", "advisory_only": True})
    if metrics["output_buffer"] >= metrics["output_capacity"]:
        alerts.append({"code": "OUTPUT_BUFFER_FULL", "severity": "INFO", "detail": "Output buffer at capacity", "advisory_only": True})
    return alerts
