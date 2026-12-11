import math

import numpy as np
import pytest

from faves.analysis import VehicleRun, latency_cdf, read_results, state_miss_ratio, time_to_compromise_cdf
from faves.policies import Policy


def _run(latencies_ms, missed=(), compromised_s=None):
    generated = {i: 10.0 * i for i in range(len(latencies_ms))}
    authenticated = {i: generated[i] + latency / 1000 for i, latency in enumerate(latencies_ms)}
    return VehicleRun(Policy.OFA, generated, authenticated, set(missed), compromised_s)


def test_latency_cdf_averages_the_repetitions():
    estimate = latency_cdf([_run([5, 15]), _run([5, 5])], [1, 10, 20])
    assert estimate.mean == pytest.approx([0, 0.75, 1])
    assert estimate.margin[0] == 0
    assert estimate.margin[1] > 0


def test_state_miss_ratio_uses_time_windows():
    estimate = state_miss_ratio([_run([1] * 4, missed=[0, 1, 3])], window_s=20)
    assert estimate.x == pytest.approx([20, 40])
    assert estimate.mean == pytest.approx([1, 0.5])


def test_time_to_compromise_counts_the_vehicles_never_compromised():
    estimate = time_to_compromise_cdf([_run([1], compromised_s=30), _run([1])], [10, 60])
    assert estimate.mean == pytest.approx([0, 0.5])
    assert _run([1]).time_to_compromise_s() == math.inf


def test_read_results(tmp_path):
    (tmp_path / "rep-#0.events.csv").write_text(
        "timestamp_s,module_id,event_kind,meta_json\n"
        '0.0,veh0,vehicle.policy,"{""policy"": ""ofa""}"\n'
        '0.0,veh0,message.generated,"{""vehicle"": ""veh0"", ""sequence"": 0}"\n'
        '0.04,EN_0,message.authenticated,"{""vehicle"": ""veh0"", ""sequence"": 0}"\n'
        '0.01,EN_0,state.missed,"{""vehicle"": ""veh0"", ""sequence"": 0}"\n'
        '7.0,attacker,state.compromised,"{""edge"": ""EN_0"", ""vehicles"": [""veh0""]}"\n'
        '9.0,attacker,state.compromised,"{""edge"": ""EN_0"", ""vehicles"": [""veh0""]}"\n'
    )
    (run,) = read_results(tmp_path)[Policy.OFA]
    assert run.latencies_s() == pytest.approx(np.array([0.04]))
    assert run.missed == {0}
    assert run.time_to_compromise_s() == 7.0
