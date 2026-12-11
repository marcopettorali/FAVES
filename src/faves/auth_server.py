"""Authentication servers: store and distribute the authentication state of a domain."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum

from citynetsim.net import DeviceModule, Packet, TransmissionEvent
from citynetsim.visuals import draw_packet

from .distributions import Link
from .infrastructure import Federation, server_id
from .tls import Psk


class Control(StrEnum):
    """Packets that carry the authentication state among edge nodes (ENs) and servers (ASs)."""

    REGISTER = "state.register"  # EN -> AS: store this state.
    REQUEST = "state.request"  # EN -> AS: send me this state.
    RESPONSE = "state.response"  # AS -> EN.
    INSTALL = "state.install"  # AS -> EN or EN -> EN: proactive distribution.
    PEER_REQUEST = "state.peer_request"  # AS -> origin AS.
    PEER_RESPONSE = "state.peer_response"  # Origin AS -> AS.
    PEER_INSTALL = "state.peer_install"  # AS -> AS: proactive distribution.


@dataclass(slots=True, kw_only=True)
class AuthenticationServer(DeviceModule):
    domain_id: str
    federation: Federation
    kind: str = "auth_server"
    color: tuple[int, int, int, int] = (25, 115, 210, 220)

    psks: dict[str, Psk] = field(default_factory=dict, init=False, repr=False)
    # ENs waiting for the answer of the origin AS, by vehicle.
    _waiting_edges: dict[str, list[str]] = field(default_factory=dict, init=False, repr=False)

    def initialize(self) -> None:
        overlay = self.context.overlay
        icon = overlay.draw_shape(
            *self.position,
            "star",
            width_m=40.0,
            height_m=40.0,
            background_color=self.color,
            object_id=f"{self.id}:body",
        )
        overlay.draw_text_around_object(icon, f"{self.id}", height_m=5, object_id=f"{self.id}:label")

    def handle_packet(self, packet: Packet, event: TransmissionEvent) -> None:
        del event
        psk: Psk = packet.payload
        match packet.payload_type:
            case Control.REGISTER:
                self._register(psk, source_edge_id=packet.src)
            case Control.REQUEST:
                self._answer_edge(psk, edge_id=packet.src)
            case Control.PEER_REQUEST:
                self._transmit_to_server(packet.src, Control.PEER_RESPONSE, psk)
            case Control.PEER_RESPONSE:
                self._receive_from_origin(psk)
            case Control.PEER_INSTALL:
                if self._store(psk):
                    self._install_on_domain(psk)

    def _store(self, psk: Psk) -> bool:
        """Store a state and return whether it is new."""
        is_new = self.psks.get(psk.vehicle_id) != psk
        self.psks[psk.vehicle_id] = psk
        return is_new

    def _register(self, psk: Psk, *, source_edge_id: str) -> None:
        policy = self.federation.policy(psk.vehicle_id)
        if not self._store(psk) or not policy.pushes_to_domain:
            return
        self._install_on_domain(psk, except_edge_id=source_edge_id)
        if policy.pushes_to_federation:
            for domain_id in sorted(set(self.federation.domain_of_edge.values())):
                if domain_id != self.domain_id:
                    self._transmit_to_server(server_id(domain_id), Control.PEER_INSTALL, psk)

    def _answer_edge(self, psk: Psk, *, edge_id: str) -> None:
        """Send the state to a local edge node, after retrieving it from the origin AS if needed."""
        if self.psks.get(psk.vehicle_id) == psk:
            self._transmit_to_edge(edge_id, Control.RESPONSE, psk)
            return
        self._waiting_edges.setdefault(psk.vehicle_id, []).append(edge_id)
        request = Control.PEER_REQUEST
        self._transmit_to_server(
            server_id(psk.origin_domain_id), request, psk, size_bytes=self.federation.tls.sizes.psk_request
        )

    def _receive_from_origin(self, psk: Psk) -> None:
        self._store(psk)
        waiting = self._waiting_edges[psk.vehicle_id]
        edge_id = waiting.pop(0)
        if self.federation.policy(psk.vehicle_id).pushes_to_domain:
            self._install_on_domain(psk, except_edge_id=edge_id)
        self._transmit_to_edge(edge_id, Control.RESPONSE, psk)

    def _install_on_domain(self, psk: Psk, *, except_edge_id: str | None = None) -> None:
        for edge_id in self.federation.edges_of(self.domain_id):
            if edge_id != except_edge_id:
                self._transmit_to_edge(edge_id, Control.INSTALL, psk)

    def _transmit_to_edge(self, edge_id: str, kind: Control, psk: Psk) -> None:
        self._transmit(edge_id, kind, psk, self.federation.tls.sizes.psk_transfer, self.federation.links.server_to_edge)

    def _transmit_to_server(self, dst: str, kind: Control, psk: Psk, *, size_bytes: int | None = None) -> None:
        size = self.federation.tls.sizes.psk_transfer if size_bytes is None else size_bytes
        self._transmit(dst, kind, psk, size, self.federation.links.server_to_server)

    def _transmit(self, dst: str, kind: Control, psk: Psk, size_bytes: int, link: Link) -> None:
        self.send(
            self.make_packet(src=self.id, dst=dst, payload_type=kind, payload=psk),
            latency_s=link.transmission_time_s(size_bytes),
        )
        receiver = self.nodes.get(dst)
        if receiver is not None:
            draw_packet(self, receiver, color="blue")
