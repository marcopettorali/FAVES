"""Deployments: the positions and the domains of the edge nodes of a city.

A deployment is a JSON file:

    {"map": "<SUMO network, relative to this file>",
     "edge_nodes": {"EN_0": {"domain": "domain_3", "x": 1200.0, "y": 340.5}, ...}}
"""

from __future__ import annotations

import json
import math
import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True, slots=True)
class Deployment:
    map_file: Path
    positions: dict[str, tuple[float, float]]
    domains: dict[str, str]

    def __post_init__(self) -> None:
        if not self.positions:
            raise ValueError("a deployment needs at least one edge node")
        if self.positions.keys() != self.domains.keys():
            raise ValueError("every edge node needs a position and a domain")

    @classmethod
    def load(cls, path: str | Path) -> Deployment:
        path = Path(path)
        content = json.loads(path.read_text(encoding="utf-8"))
        nodes = content["edge_nodes"]
        return cls(
            map_file=(path.parent / content["map"]).resolve(),
            positions={edge_id: (float(node["x"]), float(node["y"])) for edge_id, node in nodes.items()},
            domains={edge_id: str(node["domain"]) for edge_id, node in nodes.items()},
        )

    def save(self, path: str | Path) -> None:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        # A relative path keeps the deployment valid when the whole project is moved.
        map_file = os.path.relpath(self.map_file.resolve(), path.parent.resolve())
        nodes = {
            edge_id: {"domain": self.domains[edge_id], "x": round(x, 3), "y": round(y, 3)}
            for edge_id, (x, y) in self.positions.items()
        }
        content = {"map": Path(map_file).as_posix(), "edge_nodes": nodes}
        path.write_text(json.dumps(content, indent=1) + "\n", encoding="utf-8")

    def domain_ids(self) -> list[str]:
        return sorted(set(self.domains.values()))

    def domain_center(self, domain_id: str) -> tuple[float, float]:
        points = [self.positions[edge_id] for edge_id, domain in self.domains.items() if domain == domain_id]
        return sum(x for x, _ in points) / len(points), sum(y for _, y in points) / len(points)

    def neighbors(self, edge_id: str, radius_m: float) -> tuple[str, ...]:
        """Return the other edge nodes within a radius."""
        position = self.positions[edge_id]
        return tuple(
            other_id
            for other_id, other in self.positions.items()
            if other_id != edge_id and math.dist(position, other) <= radius_m
        )
