"""Vehicles: send periodic messages to the closest edge node, authenticating when needed."""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from citynetsim.net import NodeState, Packet, TimerMessage, TransmissionEvent
from citynetsim.net import VehicleModule as BaseVehicle
from citynetsim.visuals import draw_packet

from .infrastructure import Federation
from .policies import Policy
from .tls import Flight, Message, Psk, Stage

MESSAGE_TIMER = "message"


@dataclass(slots=True, kw_only=True)
class Vehicle(BaseVehicle):
    """Vehicle-side TLS state machine."""

    federation: Federation
    edge_positions: dict[str, tuple[float, float]]
    message_interval_s: float

    _psk: Psk | None = field(default=None, init=False, repr=False)
    _sessions: set[str] = field(default_factory=set, init=False, repr=False)
    _pending_handshakes: dict[str, Message] = field(default_factory=dict, init=False, repr=False)
    _pending_resumptions: set[str] = field(default_factory=set, init=False, repr=False)
    _next_sequence: int = field(default=0, init=False, repr=False)

    @property
    def policy(self) -> Policy:
        return self.federation.policy(self.id)

    def initialize(self) -> None:
        self.emit_event("vehicle.policy", policy=str(self.policy))
        self.schedule_periodic(MESSAGE_TIMER, interval_s=self.message_interval_s, fire_immediately=True)

    def handle_timer(self, timer: TimerMessage) -> None:
        if timer.name == MESSAGE_TIMER:
            self._generate_message()
        else:
            self._complete_stage(Stage(timer.name), *timer.payload)

    def handle_packet(self, packet: Packet, event: TransmissionEvent) -> None:
        del event
        edge_id = packet.src
        match packet.payload_type:
            case Flight.SERVER_HELLO if edge_id in self._pending_handshakes:
                self._start_stage(Stage.FULL_CLIENT_FINISHED, edge_id)
            case Flight.RESUMPTION_SERVER_HELLO if edge_id in self._pending_resumptions:
                self._start_stage(Stage.RESUMPTION_CLIENT_FINISHED, edge_id)
            case Flight.NEW_SESSION_TICKET:
                self._start_stage(Stage.PROCESS_TICKET, edge_id, packet.payload)

    def _generate_message(self) -> None:
        if self.node is None:  # Not on the road.
            return
        edge_id = self._closest_edge(self.node)
        message = Message(self._next_sequence, self.time_s)
        self._next_sequence += 1
        self.emit_event("message.generated", vehicle=self.id, sequence=message.sequence, edge=edge_id)

        if edge_id in self._sessions:
            self._start_stage(Stage.PROTECT_DATA, edge_id, message)
        elif not self.policy.is_federated or self._psk is None:
            if edge_id not in self._pending_handshakes:
                self._pending_handshakes[edge_id] = message
                self._start_stage(Stage.FULL_CLIENT_HELLO, edge_id)
        elif edge_id not in self._pending_resumptions:
            self._pending_resumptions.add(edge_id)
            self._start_stage(Stage.RESUMPTION_CLIENT_HELLO, edge_id, message)

    def _start_stage(self, stage: Stage, edge_id: str, data: object = None) -> None:
        self.schedule_after(self.federation.tls.stage_delay_s(stage), stage, payload=(edge_id, data))

    def _complete_stage(self, stage: Stage, edge_id: str, data: object) -> None:
        sizes = self.federation.tls.sizes
        match stage:
            case Stage.FULL_CLIENT_HELLO:
                if self.node is not None:
                    message = self._pending_handshakes[edge_id]
                    self._transmit(edge_id, Flight.CLIENT_HELLO, sizes.client_hello, message)
            case Stage.FULL_CLIENT_FINISHED:
                message = self._pending_handshakes.pop(edge_id, None)
                if message is not None:
                    self._transmit(edge_id, Flight.CLIENT_FINISHED, sizes.client_finished_and_message, message)
                    self._sessions.add(edge_id)
            case Stage.RESUMPTION_CLIENT_HELLO:
                self._transmit(edge_id, Flight.EARLY_DATA, sizes.early_data, (self._psk, data))
            case Stage.RESUMPTION_CLIENT_FINISHED:
                self._transmit(edge_id, Flight.RESUMPTION_CLIENT_FINISHED, sizes.resumption_client_finished)
                self._pending_resumptions.discard(edge_id)
                self._sessions.add(edge_id)
            case Stage.PROTECT_DATA:
                self._transmit(edge_id, Flight.APPLICATION_DATA, sizes.application_data, data)
            case Stage.PROCESS_TICKET:
                # The first PSK is used across the whole federation.
                if self.policy.is_federated and self._psk is None:
                    self._psk = data

    def _transmit(self, edge_id: str, flight: Flight, size_bytes: int, payload: object = None) -> None:
        self.send(
            self.make_packet(src=self.id, dst=edge_id, payload_type=flight, payload=payload),
            latency_s=self.federation.links.vehicle_to_edge.transmission_time_s(size_bytes),
        )
        receiver = self.nodes.get(edge_id)
        if receiver is not None:
            draw_packet(self, receiver, color="red" if flight is Flight.CLIENT_HELLO else "green")

    def _closest_edge(self, node: NodeState) -> str:
        positions = self.edge_positions
        return min(
            positions,
            key=lambda edge_id: (
                math.hypot(node.x - positions[edge_id][0], node.y - positions[edge_id][1]),
                edge_id,
            ),
        )
