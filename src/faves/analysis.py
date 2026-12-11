"""Metrics: authentication latency, state-miss ratio, and time to compromise.

Each metric is computed within each repetition and then averaged across
repetitions, which are independent, with a Student's t confidence interval.
"""

from __future__ import annotations

import csv
import json
import math
from collections.abc import Iterable, Sequence
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from scipy.stats import t as student_t

from .policies import Policy

CONFIDENCE = 0.95


@dataclass(slots=True)
class VehicleRun:
    """What a vehicle experienced in a repetition."""

    policy: Policy
    generated_s: dict[int, float] = field(default_factory=dict)
    authenticated_s: dict[int, float] = field(default_factory=dict)
    missed: set[int] = field(default_factory=set)
    compromised_s: float | None = None

    def latencies_s(self) -> np.ndarray:
        """Return the authentication latency of each message, in order."""
        return np.array([self.authenticated_s[i] - self.generated_s[i] for i in sorted(self.authenticated_s)])

    def time_to_compromise_s(self) -> float:
        """Return the time from the first message, infinite if the state was not compromised."""
        return math.inf if self.compromised_s is None else self.compromised_s - self.generated_s[0]


@dataclass(frozen=True, slots=True)
class Estimate:
    """A mean across repetitions, with the half-width of its confidence interval."""

    x: np.ndarray
    mean: np.ndarray
    margin: np.ndarray


def read_repetition(path: str | Path) -> dict[str, VehicleRun]:
    """Read the event log of a repetition."""
    runs: dict[str, VehicleRun] = {}
    with Path(path).open(newline="", encoding="utf-8") as source:
        for row in csv.DictReader(source):
            time_s, meta = float(row["timestamp_s"]), json.loads(row["meta_json"] or "{}")
            match row["event_kind"]:
                case "vehicle.policy":
                    runs[row["module_id"]] = VehicleRun(Policy(meta["policy"]))
                case "message.generated":
                    runs[meta["vehicle"]].generated_s[meta["sequence"]] = time_s
                case "message.authenticated":
                    runs[meta["vehicle"]].authenticated_s[meta["sequence"]] = time_s
                case "state.missed":
                    runs[meta["vehicle"]].missed.add(meta["sequence"])
                case "state.compromised":
                    for vehicle_id in meta["vehicles"]:
                        if runs[vehicle_id].compromised_s is None:
                            runs[vehicle_id].compromised_s = time_s
    return runs


def read_results(directory: str | Path, processes: int = 1) -> dict[Policy, list[VehicleRun]]:
    """Read all the repetitions of an experiment, grouped by policy.

    Only one vehicle per policy and repetition is kept, since vehicles that
    share a repetition are not independent.
    """
    paths = sorted(Path(directory).rglob("rep-#*.events.csv"))
    if not paths:
        raise FileNotFoundError(f"no event logs in {directory}")
    if processes > 1:
        with ProcessPoolExecutor(max_workers=min(processes, len(paths))) as pool:
            repetitions = list(pool.map(read_repetition, paths, chunksize=4))
    else:
        repetitions = [read_repetition(path) for path in paths]
    results: dict[Policy, list[VehicleRun]] = {}
    for runs in repetitions:
        seen: set[Policy] = set()
        for run in runs.values():
            if run.policy not in seen and run.authenticated_s:
                seen.add(run.policy)
                results.setdefault(run.policy, []).append(run)
    return {policy: results[policy] for policy in Policy if policy in results}


def latency_cdf(runs: Iterable[VehicleRun], latencies_ms: Sequence[float]) -> Estimate:
    """CDF of the authentication latency of the messages."""
    grid = np.asarray(latencies_ms, dtype=float)
    rows = []
    for run in runs:
        ordered = np.sort(run.latencies_s()) * 1000
        rows.append(np.searchsorted(ordered, grid, side="right") / len(ordered))
    return _estimate(grid, rows)


def state_miss_ratio(runs: Iterable[VehicleRun], window_s: float = 300.0) -> Estimate:
    """Fraction of the messages sent in each time window that cause a state miss."""
    runs = list(runs)
    count = math.ceil((max(max(run.generated_s.values()) for run in runs) + 1e-9) / window_s)
    rows = []
    for run in runs:
        sent, missed = np.zeros(count), np.zeros(count)
        for sequence, time_s in run.generated_s.items():
            sent[int(time_s // window_s)] += 1
            missed[int(time_s // window_s)] += sequence in run.missed
        rows.append(np.divide(missed, sent, out=np.full(count, np.nan), where=sent > 0))
    return _estimate(window_s * np.arange(1, count + 1), rows)


def time_to_compromise_cdf(runs: Iterable[VehicleRun], times_s: Sequence[float]) -> Estimate:
    """CDF of the time that the attacker needs to obtain the authentication state."""
    grid = np.asarray(times_s, dtype=float)
    return _estimate(grid, [run.time_to_compromise_s() <= grid for run in runs])


def _estimate(x: np.ndarray, rows: list[np.ndarray]) -> Estimate:
    values = np.asarray(rows, dtype=float)
    counts = np.sum(np.isfinite(values), axis=0)
    if values.shape[0] < 2:
        return Estimate(x, values[0], np.zeros_like(x, dtype=float))
    deviation = np.nanstd(values, axis=0, ddof=1)
    margin = student_t.ppf(0.5 + CONFIDENCE / 2, counts - 1) * deviation / np.sqrt(counts)
    return Estimate(x, np.nanmean(values, axis=0), margin)
