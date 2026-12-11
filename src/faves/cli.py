"""Command line of FAVES."""

from __future__ import annotations

import argparse
import tomllib
from pathlib import Path
from typing import Any


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    return args.run(args)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="faves", description=__import__("faves").__doc__)
    commands = parser.add_subparsers(required=True)

    run = commands.add_parser("run", help="run an experiment")
    run.add_argument("experiment", type=Path, help="TOML file of the experiment")
    run.add_argument(
        "settings",
        nargs="*",
        help="settings to override, e.g. deployment.domains=16; a list, e.g. [8,16], runs all its values",
    )
    run.add_argument("--rep", type=int, help="run only this repetition")
    run.add_argument("--gui", action="store_true", help="show one repetition in the SUMO GUI")
    run.set_defaults(run=_run)

    plot = commands.add_parser("plot", help="plot the results of an experiment")
    plot.add_argument("results", type=Path, help="output directory of the experiment, e.g. out/livorno")
    plot.add_argument("--output", type=Path, help="image to write (default: results.png in that directory)")
    plot.add_argument("--processes", type=int, default=4, help="processes that read the event logs")
    plot.set_defaults(run=_plot)

    place = commands.add_parser("place", help="place edge nodes on a map and assign them to domains")
    place.add_argument("map", type=Path, help="SUMO network (.net.xml)")
    place.add_argument("output", type=Path, help="deployment file to write (.json)")
    place.add_argument("--edge-nodes", type=int, required=True)
    place.add_argument("--domains", type=int, default=1)
    place.add_argument("--organization", choices=("clustered", "random"), default="clustered")
    place.add_argument("--spacing", type=float, default=200.0, help="side of the cells of the map, in meters")
    place.add_argument("--seed", type=int, default=0, help="seed of the random organization")
    place.set_defaults(run=_place)
    return parser


def _run(args: argparse.Namespace) -> int:
    from citynetsim.execution.cli import run_experiments

    from .experiment import Experiment, sweep

    for overrides in sweep(_parse_settings(args.settings)):
        experiment = Experiment(args.experiment, overrides)
        print(f"Experiment: {experiment.name}", flush=True)
        status = run_experiments(experiment.repetitions(), rep=args.rep, gui=args.gui)
        if status:
            return status
    return 0


def _plot(args: argparse.Namespace) -> int:
    from .analysis import read_results
    from .plotting import plot

    output = args.output or args.results / "results.png"
    plot(read_results(args.results, processes=args.processes), output)
    print(output)
    return 0


def _place(args: argparse.Namespace) -> int:
    from .placement import place

    deployment = place(
        args.map,
        edge_nodes=args.edge_nodes,
        domains=args.domains,
        organization=args.organization,
        spacing_m=args.spacing,
        seed=args.seed,
    )
    deployment.save(args.output)
    print(args.output)
    return 0


def _parse_settings(settings: list[str]) -> dict[str, Any]:
    """Parse ``key=value`` arguments. Values follow the TOML syntax, but strings need no quotes."""
    parsed = {}
    for setting in settings:
        key, separator, value = setting.partition("=")
        if not separator or not key:
            raise SystemExit(f"settings must have the form key=value: {setting}")
        items = value[1:-1].split(",") if value.startswith("[") and value.endswith("]") else None
        parsed[key] = _parse_value(value) if items is None else [_parse_value(item.strip()) for item in items]
    return parsed


def _parse_value(text: str) -> Any:
    try:
        return tomllib.loads(f"value = {text}")["value"]
    except tomllib.TOMLDecodeError:
        return text


if __name__ == "__main__":
    raise SystemExit(main())
