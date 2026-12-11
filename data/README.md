# Data

Distributions are CSV files that list the possible values and their
probabilities.

| Path | Content | Source |
|---|---|---|
| `maps/livorno.net.xml` | Road network of Livorno, Italy, for SUMO | [OpenStreetMap](https://www.openstreetmap.org/copyright), © OpenStreetMap contributors, available under the [Open Database License](https://opendatacommons.org/licenses/odbl/) |
| `edge_nodes/` | Positions and domains of the edge nodes | Generated with `faves place` |
| `links/its-g5.csv`, `links/c-v2x-pc5.csv` | Throughput of the wireless links, in MB/s | Derived from V. Maglogiannis et al., "Experimental V2X evaluation for C-V2X and ITS-G5 technologies in a real-life highway environment," *IEEE Trans. Netw. Service Manag.*, vol. 19, no. 2, 2022 |
| `links/edge-*.csv`, `links/server-server.csv` | Throughput of the wired links, in MB/s | Derived from [IWQoS23EdgeMeasurements](https://github.com/henrycoding/IWQoS23EdgeMeasurements): H. Zhang et al., "Large-scale measurements and optimizations on latency in edge clouds," *IEEE Trans. Cloud Comput.*, vol. 12, no. 4, 2024 |
| `tls/` | Processing times of TLS 1.3, in seconds | Our measurements: the vehicle on a Raspberry Pi 4B+, the edge node on a Dell Pro Max GB10 |
