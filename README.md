# FAVES

**FAVES (Federated Authentication for Vehicular Edge Simulator)** simulates how
vehicles authenticate with the edge nodes of a city, when these belong to
different administrative domains.

Sharing the authentication state of a vehicle among edge nodes makes
authentication faster, but gives attackers more places to steal it from. FAVES
measures both sides of this trade-off under different policies.

It is built on [CityNetSim](https://github.com/marcopettorali/CityNetSim), with
the traffic simulated by [SUMO](https://eclipse.dev/sumo/) on real road networks.

## Policies

| Name | Policy | Where the authentication state is stored |
|---|---|---|
| `ia` | Independent Authentication | Only at the edge node that generated it |
| `ofa` | On-demand Federated Authentication | At the edge nodes that the vehicle reaches, which retrieve it from the authentication servers |
| `pfa_global` | Proactive Federated Authentication, Global | At all the edge nodes, in advance |
| `pfa_domain` | PFA Domain | At all the edge nodes of the domains that the vehicle enters |
| `pfa_neighbors` | PFA Neighbors | At the edge nodes close to those that the vehicle reaches |
| `pfa_same_domain_neighbors` | PFA Same-domain Neighbors | As above, but within the same domain |

Authentication uses TLS 1.3: a full handshake with certificates, or a session
resumption with 0-RTT early data when the edge node has the state. Transmission
and processing times come from [real measurements](data/README.md).

## Installation

FAVES requires Python 3.11 or later. SUMO is installed as a dependency.

```bash
git clone https://github.com/marcopettorali/FAVES
cd FAVES
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
```

## Usage

Run an experiment, which compares all the policies in Livorno, Italy, and plot
its results:

```bash
faves run experiments/livorno.toml
faves plot out/livorno
```

The figure shows three metrics:

- **authentication latency**: time from the generation of a message until the
  edge node has authenticated it;
- **state-miss ratio**: fraction of the messages that reach an edge node without
  the authentication state of the vehicle;
- **time to compromise**: time that an attacker needs to steal the state.

Any setting of [the experiment](experiments/livorno.toml) can be changed from
the command line. A list runs all its values:

```bash
faves run experiments/livorno.toml deployment.organization=random deployment.domains=[8,16]
```

Watch a repetition in the SUMO GUI:

```bash
faves run experiments/livorno.toml --gui
```

Place edge nodes on another map:

```bash
citynetsim netconvert maps/pisa.osm data/maps/pisa.net.xml
faves place data/maps/pisa.net.xml data/edge_nodes/pisa-50en-4dom-clustered.json --edge-nodes 50 --domains 4
```

## Assumptions

- Vehicles are authenticated by the closest edge node.
- Transmissions are reliable.
- An attack on an edge node is independent of the others. If it succeeds, it
  obtains all the states stored there.
- States do not expire.

## Development

```bash
pip install -e ".[dev]"
pytest
ruff check . && ruff format --check .
```

## License

FAVES is free software, released under the
[GNU General Public License v3.0](LICENSE) or later. The data have
[their own sources](data/README.md).
