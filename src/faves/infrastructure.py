"""What vehicles, edge nodes, and authentication servers have in common."""

from __future__ import annotations

from dataclasses import dataclass

from .distributions import Link
from .policies import Policy
from .tls import TlsModel


@dataclass(frozen=True, slots=True)
class Links:
    """The links among vehicles, edge nodes (ENs), and authentication servers (ASs)."""

    vehicle_to_edge: Link
    edge_to_vehicle: Link
    edge_to_server: Link
    server_to_edge: Link
    server_to_server: Link
    edge_to_edge: Link


@dataclass(slots=True)
class Federation:
    """Configuration shared by all the nodes of a simulation."""

    links: Links
    tls: TlsModel
    policy_by_vehicle: dict[str, Policy]
    domain_of_edge: dict[str, str]
    neighbor_radius_m: float

    def policy(self, vehicle_id: str) -> Policy:
        return self.policy_by_vehicle[vehicle_id]

    def edges_of(self, domain_id: str) -> list[str]:
        return [edge_id for edge_id, domain in self.domain_of_edge.items() if domain == domain_id]


def server_id(domain_id: str) -> str:
    """Return the module ID of the authentication server of a domain."""
    return f"AS_{domain_id}"
