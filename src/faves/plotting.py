"""The three metrics of an experiment in one figure."""

from __future__ import annotations

from pathlib import Path

import numpy as np

from .analysis import VehicleRun, latency_cdf, state_miss_ratio, time_to_compromise_cdf
from .policies import Policy

STYLES = {
    Policy.IA: ("IA", "#000000", "x"),
    Policy.OFA: ("OFA", "#332288", "."),
    Policy.PFA_GLOBAL: ("PFA Global", "#0072b2", "v"),
    Policy.PFA_DOMAIN: ("PFA Domain", "#d55e00", "^"),
    Policy.PFA_NEIGHBORS: ("PFA Neighbors", "#56b4e9", "D"),
    Policy.PFA_SAME_DOMAIN_NEIGHBORS: ("PFA S.D. Neighbors", "#ddcc77", "o"),
}


def plot(results: dict[Policy, list[VehicleRun]], path: str | Path) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    stay_s = max(max(run.generated_s.values()) for runs in results.values() for run in runs)
    figure, (latency, misses, compromise) = plt.subplots(1, 3, figsize=(13, 3.6), layout="constrained")
    for policy, runs in results.items():
        label, color, marker = STYLES[policy]
        for axis, estimate, x_scale, y_scale in (
            (latency, latency_cdf(runs, np.arange(0, 60.5, 0.5)), 1, 1),
            (misses, state_miss_ratio(runs), 1 / 60, 100),
            (compromise, time_to_compromise_cdf(runs, np.linspace(0, stay_s, 121)), 1 / 60, 1),
        ):
            x, y, margin = estimate.x * x_scale, estimate.mean * y_scale, estimate.margin * y_scale
            every = max(1, len(x) // 12)
            axis.plot(x, y, label=label, color=color, marker=marker, markevery=every, markersize=5)
            axis.fill_between(x, y - margin, y + margin, color=color, alpha=0.15, linewidth=0)
    latency.set(xlabel="Authentication latency (ms)", ylabel="CDF", xlim=(0, 60), ylim=(None, 1.01))
    misses.set(xlabel="Time (min)", ylabel="State-miss ratio (%)", xlim=(0, None), ylim=(0, None))
    compromise.set(xlabel="Time to compromise (min)", ylabel="CDF", xlim=(0, stay_s / 60), ylim=(0, 1.01))
    for axis in (latency, misses, compromise):
        axis.grid(alpha=0.3)
    latency.legend(fontsize=8)
    figure.savefig(path, dpi=150)
    plt.close(figure)
