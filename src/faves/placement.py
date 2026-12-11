"""Placement of the edge nodes on a map, and their assignment to domains.

The map is divided into square cells. Edge nodes are placed on the roads of
the cells with more roads, each as far as possible from the others.
"""

from __future__ import annotations

import math
import random
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path

from .deployment import Deployment

Point = tuple[float, float]
Segment = tuple[Point, Point]

CENTER_BIAS = 0.5
"""How much the cells close to the center of the map are preferred."""


def place(
    map_file: str | Path,
    *,
    edge_nodes: int,
    domains: int = 1,
    organization: str = "clustered",
    spacing_m: float = 200.0,
    seed: int = 0,
) -> Deployment:
    """Place edge nodes on a map and assign them to domains of equal size.

    Domains are either ``clustered``, i.e. contiguous regions, or ``random``.
    """
    if not 1 <= domains <= edge_nodes:
        raise ValueError("domains must be between 1 and the number of edge nodes")
    points = _place_on_roads(_Roads.load(map_file), edge_nodes, spacing_m)
    if organization == "clustered":
        names = _clustered_domains(points, domains)
    elif organization == "random":
        names = [f"domain_{index % domains}" for index in range(edge_nodes)]
        random.Random(seed).shuffle(names)
    else:
        raise ValueError(f"unknown organization: {organization}")
    # Edge nodes are sorted by name, so that a deployment does not depend on the placement order.
    nodes = sorted((f"EN_{index}", point, name) for index, (point, name) in enumerate(zip(points, names, strict=True)))
    return Deployment(
        map_file=Path(map_file),
        positions={edge_id: point for edge_id, point, _ in nodes},
        domains={edge_id: name for edge_id, _, name in nodes},
    )


@dataclass(frozen=True, slots=True)
class _Roads:
    segments: list[Segment]
    width: float
    height: float

    @classmethod
    def load(cls, map_file: str | Path) -> _Roads:
        root = ET.parse(map_file).getroot()
        x0, y0, x1, y1 = map(float, root.find("location").get("convBoundary").split(","))
        segments = []
        for edge in root.findall("edge"):
            if edge.get("from") is None or edge.get("to") is None:  # Internal edges of a junction.
                continue
            for lane in edge.findall("lane"):
                points = [tuple(map(float, point.split(",")[:2])) for point in lane.get("shape").split()]
                segments.extend(zip(points, points[1:], strict=False))
        return cls(segments, x1 - x0, y1 - y0)


@dataclass(frozen=True, slots=True)
class _Cell:
    key: tuple[int, int]
    point: Point  # On a road, close to the center of mass of the roads of the cell.
    road_m: float
    score: float


def _place_on_roads(roads: _Roads, count: int, size: float) -> list[Point]:
    center = (roads.width / 2, roads.height / 2)
    cells = sorted(
        _cells(roads, size),
        key=lambda cell: (cell.score, cell.road_m, -math.dist(cell.point, center), -cell.key[1], -cell.key[0]),
        reverse=True,
    )
    if count > len(cells):
        raise ValueError(f"the map has room for {len(cells)} edge nodes; reduce their number or the spacing")
    candidates = cells[: 3 * count]
    selected = [candidates.pop(0)]
    while len(selected) < count:
        chosen = max(
            candidates,
            key=lambda cell: (min(math.dist(cell.point, other.point) for other in selected), cell.score, cell.road_m),
        )
        selected.append(chosen)
        candidates.remove(chosen)
    return [cell.point for cell in selected]


def _cells(roads: _Roads, size: float) -> list[_Cell]:
    road_m: dict[tuple[int, int], float] = {}
    moment: dict[tuple[int, int], list[float]] = {}
    segments: dict[tuple[int, int], list[Segment]] = {}
    for segment in roads.segments:
        (xa, ya), (xb, yb) = segment
        length = math.dist(*segment)
        steps = max(1, math.ceil(length / (size / 4)))
        for step in range(steps if length > 0 else 0):
            ratio = (step + 0.5) / steps
            x, y = xa + (xb - xa) * ratio, ya + (yb - ya) * ratio
            key = (
                min(max(int(x // size), 0), math.ceil(roads.width / size) - 1),
                min(max(int(y // size), 0), math.ceil(roads.height / size) - 1),
            )
            weight = length / steps
            road_m[key] = road_m.get(key, 0.0) + weight
            total = moment.setdefault(key, [0.0, 0.0])
            total[0] += x * weight
            total[1] += y * weight
            segments.setdefault(key, []).append(segment)

    center = (roads.width / 2, roads.height / 2)
    half_diagonal = math.hypot(*center)
    cells = []
    for key, length in road_m.items():
        middle = (moment[key][0] / length, moment[key][1] / length)
        points = [_closest_on_segment(middle, segment) for segment in segments[key]]
        point = min(points, key=lambda p: math.dist(middle, p))
        centrality = max(0.0, 1.0 - math.dist(point, center) / half_diagonal)
        cells.append(_Cell(key, point, length, length / size**2 * (1 + CENTER_BIAS * centrality)))
    return cells


def _closest_on_segment(point: Point, segment: Segment) -> Point:
    (xa, ya), (xb, yb) = segment
    dx, dy = xb - xa, yb - ya
    squared = dx * dx + dy * dy
    if squared == 0:
        return xa, ya
    ratio = min(1.0, max(0.0, ((point[0] - xa) * dx + (point[1] - ya) * dy) / squared))
    return xa + ratio * dx, ya + ratio * dy


def _clustered_domains(points: list[Point], count: int) -> list[str]:
    """Group the points into contiguous domains of equal size (balanced k-means)."""
    import numpy as np
    from scipy.optimize import linear_sum_assignment

    positions = np.asarray(points)
    # Start from points that are far from each other.
    centers = [positions[0]]
    while len(centers) < count:
        distance = np.min([np.sum((positions - center) ** 2, axis=1) for center in centers], axis=0)
        centers.append(positions[np.argmax(distance)])
    centers = np.asarray(centers)
    seats = np.array([index % count for index in range(len(points))])  # One seat per point, evenly split.
    assignment = None
    for _ in range(50):
        cost = np.sum((positions[:, None, :] - centers[seats][None, :, :]) ** 2, axis=2)
        previous, assignment = assignment, seats[linear_sum_assignment(cost)[1]]
        centers = np.asarray([positions[assignment == index].mean(axis=0) for index in range(count)])
        if previous is not None and np.array_equal(previous, assignment):
            break
    # Number the domains from left to right.
    order = sorted(range(count), key=lambda index: tuple(centers[index]))
    rank = {index: position for position, index in enumerate(order)}
    return [f"domain_{rank[index]}" for index in assignment]
