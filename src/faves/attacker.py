"""An attacker that tries to steal the authentication state stored at the edge nodes."""

from __future__ import annotations

import random
from dataclasses import dataclass

from citynetsim.net import BaseModule, TimerMessage

from .edge_node import EdgeNode


@dataclass(slots=True, kw_only=True)
class Attacker(BaseModule):
    """Attacks every edge node independently, as a Poisson process.

    A successful attack obtains all the states stored at the node at that time.
    """

    edge_nodes: tuple[EdgeNode, ...]
    mean_time_between_attacks_s: float
    success_probability: float

    def __post_init__(self) -> None:
        if self.mean_time_between_attacks_s <= 0:
            raise ValueError("mean_time_between_attacks_s must be positive")
        if not 0 <= self.success_probability <= 1:
            raise ValueError("success_probability must be between 0 and 1")

    def initialize(self) -> None:
        self.record_scalar("attacks", 0)
        for edge_node in self.edge_nodes:
            self._schedule_attack(edge_node)

    def handle_timer(self, timer: TimerMessage) -> None:
        edge_node: EdgeNode = timer.payload
        self.increment_scalar("attacks")
        if random.random() < self.success_probability and edge_node.psks:
            self.emit_event("state.compromised", edge=edge_node.id, vehicles=sorted(edge_node.psks))
        self._schedule_attack(edge_node)

    def _schedule_attack(self, edge_node: EdgeNode) -> None:
        self.schedule_after(random.expovariate(1.0 / self.mean_time_between_attacks_s), "attack", payload=edge_node)
