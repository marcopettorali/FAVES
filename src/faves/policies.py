"""Authentication policies."""

from __future__ import annotations

from enum import StrEnum


class Policy(StrEnum):
    """How the authentication state of a vehicle is shared among edge nodes (ENs)."""

    IA = "ia"
    """Independent Authentication: the state stays at the EN that generated it."""

    OFA = "ofa"
    """On-demand Federated Authentication: an EN retrieves the state when the vehicle arrives."""

    PFA_GLOBAL = "pfa_global"
    """Proactive Federated Authentication: the state is sent to all ENs of the federation."""

    PFA_DOMAIN = "pfa_domain"
    """The state is sent to all ENs of each domain that the vehicle enters."""

    PFA_NEIGHBORS = "pfa_neighbors"
    """The state is sent to the ENs within the neighbor radius."""

    PFA_SAME_DOMAIN_NEIGHBORS = "pfa_same_domain_neighbors"
    """The state is sent to the ENs within the neighbor radius that belong to the same domain."""

    @property
    def is_federated(self) -> bool:
        return self is not Policy.IA

    @property
    def pushes_to_domain(self) -> bool:
        return self in (Policy.PFA_GLOBAL, Policy.PFA_DOMAIN)

    @property
    def pushes_to_federation(self) -> bool:
        return self is Policy.PFA_GLOBAL

    @property
    def pushes_to_neighbors(self) -> bool:
        return self in (Policy.PFA_NEIGHBORS, Policy.PFA_SAME_DOMAIN_NEIGHBORS)
