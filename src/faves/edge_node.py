"""Edge nodes: authenticate vehicles and store their authentication state."""

from __future__ import annotations

from dataclasses import dataclass, field

from citynetsim.net import DeviceModule, Packet, TimerMessage, TransmissionEvent
from citynetsim.visuals import draw_packet

from .auth_server import Control
from .distributions import Link
from .infrastructure import Federation, server_id
from .policies import Policy
from .tls import Flight, Message, Psk, Stage


@dataclass(slots=True, kw_only=True)
class EdgeNode(DeviceModule):
    """Server-side TLS state machine and store of the authentication state."""

    domain_id: str
    federation: Federation
    neighbor_ids: tuple[str, ...] = ()
    kind: str = "edge_node"
    color: tuple[int, int, int, int] = (25, 115, 210, 220)

    psks: dict[str, Psk] = field(default_factory=dict, init=False, repr=False)
    _sessions: set[str] = field(default_factory=set, init=False, repr=False)
    _contacted_by: set[str] = field(default_factory=set, init=False, repr=False)
    _waiting_messages: dict[str, list[tuple[Psk, Message]]] = field(default_factory=dict, init=False, repr=False)
    _requested: set[str] = field(default_factory=set, init=False, repr=False)
    _pushed_to_neighbors: set[str] = field(default_factory=set, init=False, repr=False)
    # Vehicles whose state came from a neighbor: the AS learns it only when the vehicle arrives.
    _unregistered: set[str] = field(default_factory=set, init=False, repr=False)

    def initialize(self) -> None:
        overlay = self.context.overlay
        icon = overlay.draw_shape(
            *self.position,
            "rect",
            width_m=40.0,
            height_m=40.0,
            background_color=self.color,
            scale_with_zoom=False,
            object_id=f"{self.id}:body",
        )
        overlay.draw_text_around_object(icon, f"{self.id}\n{self.domain_id}", object_id=f"{self.id}:label")

    def handle_packet(self, packet: Packet, event: TransmissionEvent) -> None:
        del event
        if packet.payload_type in _FROM_VEHICLE:
            self._contacted_by.add(packet.src)
        match packet.payload_type:
            case Flight.CLIENT_HELLO:
                self._record_miss(packet.src, packet.payload)
                self._start_stage(Stage.FULL_SERVER_HELLO, packet.src)
            case Flight.CLIENT_FINISHED:
                self._start_stage(Stage.FULL_SERVER_FINISHED, packet.src, packet.payload)
            case Flight.EARLY_DATA:
                self._receive_early_data(packet.src, *packet.payload)
            case Flight.RESUMPTION_CLIENT_FINISHED:
                self._start_stage(Stage.RESUMPTION_SERVER_FINISHED, packet.src)
            case Flight.APPLICATION_DATA:
                if packet.src in self._sessions:
                    self._start_stage(Stage.UNPROTECT_DATA, packet.src, packet.payload)
                else:
                    self.increment_scalar("rejected_messages")
            case Control.RESPONSE:
                self._requested.discard(packet.payload.vehicle_id)
                self._receive_psk(packet.payload)
            case Control.INSTALL:
                self._receive_pushed_psk(packet.payload, from_neighbor=packet.src in self.neighbor_ids)

    def handle_timer(self, timer: TimerMessage) -> None:
        vehicle_id, message = timer.payload
        sizes = self.federation.tls.sizes
        match Stage(timer.name):
            case Stage.FULL_SERVER_HELLO:
                self._transmit_to_vehicle(vehicle_id, Flight.SERVER_HELLO, sizes.server_hello)
            case Stage.FULL_SERVER_FINISHED:
                self._complete_full_authentication(vehicle_id, message)
            case Stage.PREPARE_TICKET:
                self._transmit_to_vehicle(
                    vehicle_id, Flight.NEW_SESSION_TICKET, sizes.new_session_ticket, self.psks[vehicle_id]
                )
            case Stage.RESUMPTION_EARLY_DATA:
                # The message is usable as soon as it is decrypted; the handshake ends later.
                self._record_authentication(vehicle_id, message)
                self._start_stage(Stage.RESUMPTION_SERVER_HELLO, vehicle_id)
            case Stage.RESUMPTION_SERVER_HELLO:
                self._transmit_to_vehicle(vehicle_id, Flight.RESUMPTION_SERVER_HELLO, sizes.resumption_server_hello)
            case Stage.RESUMPTION_SERVER_FINISHED:
                self._sessions.add(vehicle_id)
            case Stage.UNPROTECT_DATA:
                self._record_authentication(vehicle_id, message)

    def _start_stage(self, stage: Stage, vehicle_id: str, message: Message | None = None) -> None:
        self.schedule_after(self.federation.tls.stage_delay_s(stage), stage, payload=(vehicle_id, message))

    def _complete_full_authentication(self, vehicle_id: str, message: Message) -> None:
        self._sessions.add(vehicle_id)
        self._record_authentication(vehicle_id, message)
        psk = Psk(vehicle_id, self.id, self.domain_id)
        self.psks[vehicle_id] = psk
        if self.federation.policy(vehicle_id).is_federated:
            self._register(psk)
            self._push_to_neighbors(psk)
            self._start_stage(Stage.PREPARE_TICKET, vehicle_id)

    def _receive_early_data(self, vehicle_id: str, psk: Psk, message: Message) -> None:
        if self.psks.get(vehicle_id) == psk:
            if vehicle_id in self._unregistered:
                self._register(psk)
            self._push_to_neighbors(psk)
            self._start_stage(Stage.RESUMPTION_EARLY_DATA, vehicle_id, message)
            return
        self._record_miss(vehicle_id, message)
        self._waiting_messages.setdefault(vehicle_id, []).append((psk, message))
        if vehicle_id not in self._requested:
            self._requested.add(vehicle_id)
            self._transmit(
                server_id(self.domain_id),
                Control.REQUEST,
                psk,
                self.federation.tls.sizes.psk_request,
                self.federation.links.edge_to_server,
            )

    def _receive_psk(self, psk: Psk) -> None:
        self.psks[psk.vehicle_id] = psk
        self._resume_waiting_messages(psk.vehicle_id)
        self._push_to_neighbors(psk)

    def _receive_pushed_psk(self, psk: Psk, *, from_neighbor: bool) -> None:
        vehicle_id = psk.vehicle_id
        self.psks[vehicle_id] = psk
        self._requested.discard(vehicle_id)
        self._resume_waiting_messages(vehicle_id)
        if not from_neighbor:
            self._unregistered.discard(vehicle_id)
        elif vehicle_id in self._contacted_by:
            self._register(psk)
        else:
            self._unregistered.add(vehicle_id)
        self._push_to_neighbors(psk)

    def _resume_waiting_messages(self, vehicle_id: str) -> None:
        for psk, message in self._waiting_messages.pop(vehicle_id, ()):
            if self.psks[vehicle_id] == psk:
                self._start_stage(Stage.RESUMPTION_EARLY_DATA, vehicle_id, message)
            else:
                self.increment_scalar("rejected_messages")

    def _register(self, psk: Psk) -> None:
        self._unregistered.discard(psk.vehicle_id)
        self._transmit(
            server_id(self.domain_id),
            Control.REGISTER,
            psk,
            self.federation.tls.sizes.psk_transfer,
            self.federation.links.edge_to_server,
        )

    def _push_to_neighbors(self, psk: Psk) -> None:
        """Send the state to the neighbors, once, after the vehicle has contacted this node."""
        vehicle_id = psk.vehicle_id
        policy = self.federation.policy(vehicle_id)
        if (
            not policy.pushes_to_neighbors
            or vehicle_id not in self._contacted_by
            or vehicle_id in self._pushed_to_neighbors
        ):
            return
        self._pushed_to_neighbors.add(vehicle_id)
        for neighbor_id in self.neighbor_ids:
            same_domain = self.federation.domain_of_edge[neighbor_id] == self.domain_id
            if policy is Policy.PFA_NEIGHBORS or same_domain:
                self._transmit(
                    neighbor_id,
                    Control.INSTALL,
                    psk,
                    self.federation.tls.sizes.psk_transfer,
                    self.federation.links.edge_to_edge,
                )

    def _transmit_to_vehicle(self, vehicle_id: str, flight: Flight, size_bytes: int, payload: object = None) -> None:
        self._transmit(vehicle_id, flight, payload, size_bytes, self.federation.links.edge_to_vehicle)

    def _transmit(self, dst: str, kind: str, payload: object, size_bytes: int, link: Link) -> None:
        self.send(
            self.make_packet(src=self.id, dst=dst, payload_type=kind, payload=payload),
            latency_s=link.transmission_time_s(size_bytes),
        )
        receiver = self.nodes.get(dst)
        if receiver is not None:
            draw_packet(self, receiver, color="blue")

    def _record_miss(self, vehicle_id: str, message: Message) -> None:
        self.emit_event("state.missed", vehicle=vehicle_id, sequence=message.sequence)

    def _record_authentication(self, vehicle_id: str, message: Message) -> None:
        self.emit_event("message.authenticated", vehicle=vehicle_id, sequence=message.sequence)


_FROM_VEHICLE = frozenset(
    {
        Flight.CLIENT_HELLO,
        Flight.CLIENT_FINISHED,
        Flight.EARLY_DATA,
        Flight.RESUMPTION_CLIENT_FINISHED,
        Flight.APPLICATION_DATA,
    }
)
