"""Experiments: read a TOML file and build the repetitions that CityNetSim runs."""

from __future__ import annotations

import colorsys
import copy
import itertools
import tomllib
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from citynetsim.configuration import (
    VEHICLE_DEPARTURE_MODE_RANDOM,
    VEHICLE_ROUTE_MODE_RANDOM_WAYPOINT,
    ConfigBase,
    ExistingCity,
    ResolvedExperimentConfig,
)
from citynetsim.net import VehicleModule as TrafficVehicle

from .attacker import Attacker
from .auth_server import AuthenticationServer
from .deployment import Deployment
from .distributions import Discrete, Link
from .edge_node import EdgeNode
from .infrastructure import Federation, Links, server_id
from .policies import Policy
from .tls import FlightSizes, TlsModel
from .vehicle import Vehicle

ALL_POLICIES = "all"


class Experiment:
    """The settings of an experiment, read from a TOML file.

    ``overrides`` maps dotted keys, e.g. ``"vehicles.policy"``, to new values.
    """

    def __init__(self, path: str | Path, overrides: Mapping[str, Any] | None = None) -> None:
        self.path = Path(path).resolve()
        with self.path.open("rb") as source:
            self.settings: dict[str, Any] = tomllib.load(source)
        for key, value in (overrides or {}).items():
            self._override(key, value)
        suffix = "_".join(f"{key.rsplit('.', 1)[-1]}={value}" for key, value in (overrides or {}).items())
        self.name = "_".join(filter(None, [self.settings["name"], suffix])).replace("/", "-")

    def _override(self, dotted_key: str, value: Any) -> None:
        *sections, key = dotted_key.split(".")
        table: Any = self.settings
        for section in sections:
            table = table.get(section) if isinstance(table, dict) else None
        if not isinstance(table, dict) or key not in table:
            raise KeyError(f"unknown setting: {dotted_key}")
        # Keep the type of the setting: 60 is fine where the file has 60.0, "x" is not.
        expected = type(table[key])
        if expected is float and isinstance(value, int):
            value = float(value)
        if not isinstance(value, expected):
            raise TypeError(f"{dotted_key} must be {expected.__name__}, not {type(value).__name__}")
        table[key] = value

    def file(self, configured: str) -> Path:
        """Resolve a path written in the experiment, which is relative to the TOML file."""
        return (self.path.parent / configured).resolve()

    def deployment(self) -> Deployment:
        deployment = copy.copy(self.settings["deployment"])
        return Deployment.load(self.file(deployment.pop("file").format(**deployment)))

    def policies(self) -> dict[str, Policy]:
        """Return the policy of each vehicle that runs applications.

        With ``policy = "all"``, the first vehicles follow a different policy
        each, so that a single run compares all the policies.
        """
        vehicles = self.settings["vehicles"]
        count, policy = vehicles["count"], vehicles["policy"]
        order = list(Policy) if policy == ALL_POLICIES else [Policy(policy)]
        if count < len(order):
            raise ValueError(f"comparing all the policies requires at least {len(order)} vehicles")
        active = len(order) if vehicles["others_only_drive"] else count
        return {f"veh{index}": order[index % len(order)] for index in range(active)}

    def federation(self, deployment: Deployment) -> Federation:
        links = {name: Link(Discrete.from_csv(self.file(path))) for name, path in self.settings["links"].items()}
        tls = copy.copy(self.settings["tls"])
        times = tls.pop("processing_times")
        sizes = FlightSizes(**tls)
        profile = "client-auth" if sizes.client_authentication else "no-client-auth"
        times = times.format(key_exchange=sizes.key_exchange, profile=profile)
        return Federation(
            links=Links(**links),
            tls=TlsModel.load(sizes, self.file(times)),
            policy_by_vehicle=self.policies(),
            domain_of_edge=deployment.domains,
            neighbor_radius_m=float(self.settings["deployment"]["neighbor_radius_m"]),
        )

    def modules(self) -> tuple[ExistingCity, tuple]:
        """Build the city and all the modules of a simulation."""
        vehicles, attacker = self.settings["vehicles"], self.settings["attacker"]
        deployment = self.deployment()
        federation = self.federation(deployment)
        domain_ids = deployment.domain_ids()
        colors = dict(zip(domain_ids, _distinct_colors(len(domain_ids)), strict=True))

        edge_nodes = tuple(
            EdgeNode(
                id=edge_id,
                x=x,
                y=y,
                domain_id=deployment.domains[edge_id],
                federation=federation,
                neighbor_ids=deployment.neighbors(edge_id, federation.neighbor_radius_m),
                color=colors[deployment.domains[edge_id]],
            )
            for edge_id, (x, y) in deployment.positions.items()
        )
        servers = tuple(
            AuthenticationServer(
                id=server_id(domain_id),
                x=deployment.domain_center(domain_id)[0],
                y=deployment.domain_center(domain_id)[1],
                domain_id=domain_id,
                federation=federation,
                color=colors[domain_id],
            )
            for domain_id in domain_ids
        )
        fleet = tuple(
            Vehicle(
                id=vehicle_id,
                federation=federation,
                edge_positions=deployment.positions,
                message_interval_s=float(vehicles["message_interval_s"]),
            )
            if vehicle_id in federation.policy_by_vehicle
            else TrafficVehicle(id=vehicle_id)
            for vehicle_id in (f"veh{index}" for index in range(vehicles["count"]))
        )
        attackers = (
            Attacker(
                id="attacker",
                edge_nodes=edge_nodes,
                mean_time_between_attacks_s=float(attacker["mean_time_between_attacks_s"]),
                success_probability=float(attacker["success_probability"]),
            ),
        )
        return ExistingCity(net_file=deployment.map_file), (*attackers, *fleet, *edge_nodes, *servers)

    def repetitions(self) -> list[ResolvedExperimentConfig]:
        """Build one CityNetSim configuration per repetition."""
        vehicles, simulation = self.settings["vehicles"], self.settings["simulation"]
        city, modules = self.modules()
        stay_s = float(vehicles["stay_s"])
        config_class = type(
            "FavesConfig",
            (ConfigBase,),
            {
                "name": self.name,
                "city": city,
                "modules": modules,
                "num_cores": int(simulation["processes"]),
                "step_length_s": float(simulation["step_s"]),
                "simulation_seed": int(simulation["seed"]),
                "vehicle_route_seed": int(simulation["route_seed"]),
                "vehicle_route_seed_step": 7919,
                "city_seed_step": 0,
                # Vehicles enter at the beginning; the margin lets the last messages arrive.
                "sim_duration_s": stay_s * 1.1,
                "vehicle_duration_s": stay_s,
                "vehicle_departure_mode": VEHICLE_DEPARTURE_MODE_RANDOM,
                "vehicle_route_mode": VEHICLE_ROUTE_MODE_RANDOM_WAYPOINT,
                "gitignore_out_dir": False,
                "record_packet_events": False,
                "write_metrics": False,
            },
        )
        return [config_class(repetition_index=i).to_experiment_config() for i in range(simulation["repetitions"])]


def sweep(overrides: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Expand the overrides whose value is a list into all their combinations."""
    values = [value if isinstance(value, list) else [value] for value in overrides.values()]
    return [dict(zip(overrides, combination, strict=True)) for combination in itertools.product(*values)]


def _distinct_colors(count: int) -> list[tuple[int, int, int, int]]:
    rgb = [colorsys.hsv_to_rgb(index / count, 0.8, 0.85) for index in range(count)]
    return [(round(r * 255), round(g * 255), round(b * 255), 220) for r, g, b in rgb]
