"""Probability distributions of delays and throughputs.

All draws come from NumPy's global generator, which CityNetSim seeds for each
repetition: a repetition is reproducible, and independent of the others.
"""

from __future__ import annotations

import csv
from bisect import bisect_right
from collections.abc import Sequence
from itertools import accumulate
from pathlib import Path
from typing import Protocol

import numpy as np


class Distribution(Protocol):
    def sample(self) -> float: ...


class Constant:
    """A value that is always the same."""

    def __init__(self, value: float) -> None:
        self.value = float(value)

    def sample(self) -> float:
        return self.value


class Discrete:
    """A finite set of values with their probabilities, e.g. an empirical distribution."""

    def __init__(self, values: Sequence[float], probabilities: Sequence[float]) -> None:
        if not values or len(values) != len(probabilities):
            raise ValueError("values and probabilities must be non-empty and have the same length")
        total = sum(probabilities)
        if total <= 0 or min(probabilities) < 0:
            raise ValueError("probabilities must be non-negative and not all zero")
        self.values = [float(value) for value in values]
        self._cdf = [c / total for c in accumulate(probabilities)]
        self._cdf[-1] = 1.0

    @classmethod
    def from_csv(cls, path: str | Path) -> Discrete:
        """Read a CSV file with columns ``value`` and ``probability``."""
        with Path(path).open(newline="", encoding="utf-8") as source:
            rows = list(csv.DictReader(source))
        return cls([float(row["value"]) for row in rows], [float(row["probability"]) for row in rows])

    def sample(self) -> float:
        return self.values[bisect_right(self._cdf, np.random.random())]

    def samples(self, count: int, rng: np.random.Generator) -> np.ndarray:
        """Draw many values at once, from a given generator."""
        return np.asarray(self.values)[np.searchsorted(self._cdf, rng.random(count), side="right")]


class Link:
    """A directed link with random throughput, in MB/s, drawn for each transmission."""

    def __init__(self, throughput: Distribution) -> None:
        self.throughput = throughput

    def transmission_time_s(self, size_bytes: int) -> float:
        return size_bytes / (max(self.throughput.sample(), 1e-9) * 1e6)
