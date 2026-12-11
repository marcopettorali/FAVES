from pathlib import Path

import pytest

from faves.cli import _parse_settings
from faves.deployment import Deployment
from faves.experiment import Experiment, sweep
from faves.policies import Policy

ROOT = Path(__file__).resolve().parents[1]
LIVORNO = ROOT / "experiments" / "livorno.toml"


def test_livorno_builds_all_the_modules():
    experiment = Experiment(LIVORNO, {"simulation.repetitions": 2})
    first, second = experiment.repetitions()
    assert first.vehicle_route_seed != second.vehicle_route_seed
    assert first.numpy_seed != second.numpy_seed
    kinds = [type(module).__name__ for module in first.modules]
    assert {kind: kinds.count(kind) for kind in set(kinds)} == {
        "Attacker": 1,
        "Vehicle": 6,
        "EdgeNode": 75,
        "AuthenticationServer": 8,
    }


def test_each_vehicle_follows_a_different_policy():
    assert list(Experiment(LIVORNO).policies().values()) == list(Policy)


def test_one_policy_for_all_the_vehicles():
    overrides = {"vehicles.policy": "ofa", "vehicles.count": 3, "vehicles.others_only_drive": False}
    assert set(Experiment(LIVORNO, overrides).policies().values()) == {Policy.OFA}
    assert len(Experiment(LIVORNO, overrides).policies()) == 3


@pytest.mark.parametrize(
    ("key", "value", "error"),
    [("vehicles.polcy", "ofa", KeyError), ("nothing.here", 1, KeyError), ("vehicles.count", "many", TypeError)],
)
def test_invalid_overrides_are_rejected(key, value, error):
    with pytest.raises(error):
        Experiment(LIVORNO, {key: value})


def test_settings_are_parsed_and_swept():
    settings = _parse_settings(
        ["vehicles.policy=ofa", "deployment.domains=[8, 16]", "attacker.success_probability=0.2"]
    )
    assert sweep(settings) == [
        {"vehicles.policy": "ofa", "deployment.domains": domains, "attacker.success_probability": 0.2}
        for domains in (8, 16)
    ]


@pytest.mark.parametrize("path", sorted((ROOT / "data" / "edge_nodes").glob("*.json")), ids=lambda path: path.stem)
def test_deployments_match_their_names(path):
    _, edge_nodes, domains, _ = path.stem.split("-")
    deployment = Deployment.load(path)
    assert deployment.map_file.exists()
    assert len(deployment.positions) == int(edge_nodes.removesuffix("en"))
    assert len(deployment.domain_ids()) == int(domains.removesuffix("dom"))


def test_a_saved_deployment_can_be_loaded(tmp_path):
    deployment = Deployment(tmp_path / "map.net.xml", {"EN_0": (1.0, 2.0)}, {"EN_0": "domain_0"})
    deployment.save(tmp_path / "some" / "deployment.json")
    assert Deployment.load(tmp_path / "some" / "deployment.json") == deployment
