"""The behavior of the policies, on the nodes of a small federation.

Two domains, with the edge nodes on a line, 100 m apart:

    A0 -- A1 -- A2 -- B0 -- B1
"""

from dataclasses import dataclass

import pytest
from citynetsim.net import NetworkSimulator, NodeState

from faves.auth_server import AuthenticationServer, Control
from faves.deployment import Deployment
from faves.distributions import Constant, Link
from faves.edge_node import EdgeNode
from faves.infrastructure import Federation, Links, server_id
from faves.policies import Policy
from faves.tls import Flight, FlightSizes, TlsModel
from faves.vehicle import Vehicle

POSITIONS = {"A0": (0.0, 0.0), "A1": (100.0, 0.0), "A2": (200.0, 0.0), "B0": (300.0, 0.0), "B1": (400.0, 0.0)}
DEPLOYMENT = Deployment("unused", POSITIONS, {edge_id: edge_id[0] for edge_id in POSITIONS})
INTERVAL_S = 10.0


@dataclass
class Trip:
    network: NetworkSimulator
    edges: dict[str, EdgeNode]

    def stored_at(self) -> set[str]:
        return {edge_id for edge_id, edge in self.edges.items() if "veh0" in edge.psks}

    def events(self, kind: str) -> list[int]:
        return [event.meta["sequence"] for event in self.network.runtime.event_log if event.event_kind == kind]


def drive(policy: Policy, *stops: str, radius_m: float = 100.0) -> Trip:
    """Drive a vehicle that sends one message at each stop."""
    link = Link(Constant(1.0))
    federation = Federation(
        links=Links(link, link, link, link, link, link),
        tls=TlsModel(FlightSizes(), {}),
        policy_by_vehicle={"veh0": policy},
        domain_of_edge=DEPLOYMENT.domains,
        neighbor_radius_m=radius_m,
    )
    edges = {
        edge_id: EdgeNode(
            id=edge_id,
            x=x,
            y=y,
            domain_id=DEPLOYMENT.domains[edge_id],
            federation=federation,
            neighbor_ids=DEPLOYMENT.neighbors(edge_id, radius_m),
        )
        for edge_id, (x, y) in POSITIONS.items()
    }
    servers = [AuthenticationServer(id=server_id(d), domain_id=d, federation=federation) for d in "AB"]
    vehicle = Vehicle(id="veh0", federation=federation, edge_positions=POSITIONS, message_interval_s=INTERVAL_S)
    network = NetworkSimulator(modules=[vehicle, *edges.values(), *servers])
    for index, stop in enumerate(stops):
        position = {"veh0": NodeState("veh0", *POSITIONS[stop], kind="vehicle")}
        network.step(index * INTERVAL_S, position)
        network.step(index * INTERVAL_S + INTERVAL_S / 2, position)
    return Trip(network, edges)


@pytest.mark.parametrize("policy", Policy)
def test_every_message_is_authenticated(policy):
    trip = drive(policy, "A0", "A0", "A1", "B0", "A1", "B1")
    assert trip.events("message.authenticated") == [0, 1, 2, 3, 4, 5]


@pytest.mark.parametrize(
    ("policy", "misses"),
    [
        (Policy.IA, [0, 2, 3, 4]),
        (Policy.OFA, [0, 2, 3, 4]),
        (Policy.PFA_GLOBAL, [0]),
        (Policy.PFA_DOMAIN, [0, 3]),  # The first message in each domain.
        (Policy.PFA_NEIGHBORS, [0, 4]),  # B1 is not a neighbor of A1 or A2.
        (Policy.PFA_SAME_DOMAIN_NEIGHBORS, [0, 3]),
    ],
)
def test_state_misses(policy, misses):
    stops = ["A0", "A0", "A1", "B0" if policy is not Policy.PFA_NEIGHBORS else "A2", "B1"]
    assert drive(policy, *stops).events("state.missed") == misses


@pytest.mark.parametrize(
    ("policy", "stored"),
    [
        (Policy.IA, {"A1"}),
        (Policy.OFA, {"A1"}),
        (Policy.PFA_GLOBAL, {"A0", "A1", "A2", "B0", "B1"}),
        (Policy.PFA_DOMAIN, {"A0", "A1", "A2"}),
        (Policy.PFA_NEIGHBORS, {"A0", "A1", "A2"}),
        (Policy.PFA_SAME_DOMAIN_NEIGHBORS, {"A0", "A1", "A2"}),
    ],
)
def test_where_the_state_is_stored_after_the_first_contact(policy, stored):
    assert drive(policy, "A1").stored_at() == stored


def test_neighbors_of_another_domain_receive_the_state_only_with_pfa_neighbors():
    assert drive(Policy.PFA_NEIGHBORS, "A2").stored_at() == {"A1", "A2", "B0"}
    assert drive(Policy.PFA_SAME_DOMAIN_NEIGHBORS, "A2").stored_at() == {"A1", "A2"}


def test_the_state_advances_one_hop_per_contact():
    # A1 receives the state from A0, but it sends it to A2 only when the vehicle arrives.
    assert drive(Policy.PFA_NEIGHBORS, "A0").stored_at() == {"A0", "A1"}
    assert drive(Policy.PFA_NEIGHBORS, "A0", "A1").stored_at() == {"A0", "A1", "A2"}


def _packets(trip: Trip, kind: str) -> int:
    return sum(
        event.event_kind == "packet_receive" and event.meta["payload_type"] == kind
        for event in trip.network.runtime.event_log
    )


def test_ofa_contacts_the_origin_server_once_per_domain():
    trip = drive(Policy.OFA, "A0", "A1", "B0", "B1")
    assert _packets(trip, Control.REQUEST) == 3
    assert _packets(trip, Control.PEER_REQUEST) == 1


def test_ia_never_resumes_a_session():
    trip = drive(Policy.IA, "A0", "A1", "B0")
    assert _packets(trip, Flight.CLIENT_HELLO) == 3
    assert _packets(trip, Flight.EARLY_DATA) == 0
    assert _packets(trip, Control.REGISTER) == 0
