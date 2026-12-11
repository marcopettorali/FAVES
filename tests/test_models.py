from pathlib import Path

import numpy as np
import pytest

from faves.distributions import Constant, Discrete, Link
from faves.placement import place
from faves.tls import KEY_EXCHANGE_SIZES, FlightSizes, Stage, TlsModel

DATA = Path(__file__).resolve().parents[1] / "data"


def test_discrete_distribution_follows_its_probabilities():
    np.random.seed(0)
    distribution = Discrete([1.0, 2.0], [1, 3])
    samples = [distribution.sample() for _ in range(10_000)]
    assert samples.count(2.0) / len(samples) == pytest.approx(0.75, abs=0.02)


def test_draws_depend_only_on_the_seed():
    distribution = Discrete.from_csv(DATA / "links" / "its-g5.csv")
    draws = []
    for seed in (1, 1, 2):
        np.random.seed(seed)
        draws.append([distribution.sample() for _ in range(5)])
    assert draws[0] == draws[1] != draws[2]


def test_transmission_time():
    assert Link(Constant(2.0)).transmission_time_s(1_000_000) == pytest.approx(0.5)


def test_client_authentication_makes_flights_longer():
    with_auth, without = FlightSizes(), FlightSizes(client_authentication=False)
    assert with_auth.server_hello - without.server_hello == 167
    assert with_auth.client_finished_and_message - without.client_finished_and_message == 991
    assert with_auth.early_data == 1555 + 500 + 29 + 19


@pytest.mark.parametrize("key_exchange", KEY_EXCHANGE_SIZES)
@pytest.mark.parametrize("profile", ["client-auth", "no-client-auth"])
def test_processing_times_cover_the_handshakes(key_exchange, profile):
    model = TlsModel.load(FlightSizes(key_exchange), DATA / "tls" / f"{key_exchange}-{profile}.csv")
    for stage in Stage:
        assert 0 <= model.stage_delay_s(stage) < 0.1
    assert model.stage_delay_s(Stage.FULL_CLIENT_FINISHED) > 0


@pytest.mark.parametrize("organization", ["clustered", "random"])
def test_placement(organization):
    deployment = place(DATA / "maps" / "livorno.net.xml", edge_nodes=10, domains=3, organization=organization)
    sizes = sorted(list(deployment.domains.values()).count(domain) for domain in deployment.domain_ids())
    assert sizes == [3, 3, 4]
    assert len(set(deployment.positions.values())) == 10
