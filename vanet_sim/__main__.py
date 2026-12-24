"""CLI entry point for the VANET Dynamic Topology Simulator (``python -m vanet_sim``)."""

from __future__ import annotations

import argparse
from pathlib import Path
import sys
import time
from typing import Sequence

from vanet_sim import config, sim, visualize


def build_parser() -> argparse.ArgumentParser:
    """Construct the ``vanet_sim`` command-line argument parser.

    Returns
    -------
    argparse.ArgumentParser
        Configured CLI parser with ``--density``, ``--environment``,
        ``--steps``, ``--seed``, ``--mode``, ``--out-dir``, and
        ``--visualize-only`` flags.
    """
    parser = argparse.ArgumentParser(
        prog="python -m vanet_sim",
        description=(
            "VANET Dynamic Topology Simulator coupling multi-lane IDM highway "
            "mobility with density-dependent 5.9 GHz LOS/NLOS V2X propagation."
        ),
    )
    parser.add_argument(
        "--density",
        choices=config.VALID_CLI_DENSITIES,
        default=config.DENSITY_ALL,
        help="Traffic density regime to simulate (default: all).",
    )
    parser.add_argument(
        "--environment",
        choices=config.VALID_CLI_ENVIRONMENTS,
        default=config.DEFAULT_ENVIRONMENT,
        help="Propagation environment: urban, highway, or all (default: urban).",
    )
    parser.add_argument(
        "--steps",
        type=int,
        default=config.DEFAULT_STEPS,
        help="Number of discrete simulation steps of DT_S seconds (default: 600).",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=config.DEFAULT_SEED,
        help="Seed for explicit numpy.random.Generator instances (default: 42).",
    )
    parser.add_argument(
        "--mode",
        choices=config.VALID_MODES,
        default=config.DEFAULT_MODE,
        help="Vehicle kinematics mode: idm or constant-speed debug (default: idm).",
    )
    parser.add_argument(
        "--out-dir",
        type=str,
        default=config.DEFAULT_CLI_OUT_DIR,
        help="Output directory for CSV artifacts and figures (default: ./output/).",
    )
    parser.add_argument(
        "--visualize-only",
        action="store_true",
        help="Skip simulation and re-render figures from existing CSVs in --out-dir.",
    )
    return parser


def _resolve_env_out_dir(
    base_out_dir: Path,
    environment_arg: str,
    current_env: str,
) -> Path:
    """Return CSV root directory inside ``base_out_dir`` for ``current_env``.

    Single-environment runs and the primary ``"urban"`` series of
    ``--environment all`` write to ``base_out_dir/<density>/``; the secondary
    ``"highway"`` series under ``--environment all`` writes to
    ``base_out_dir/highway/<density>/`` so neither overwrites the other.
    """
    if environment_arg == config.ENV_ALL and current_env != config.ENV_URBAN:
        return base_out_dir / current_env
    return base_out_dir


def main(argv: Sequence[str] | None = None) -> int:
    """Execute the VANET simulation and visualization CLI workflow.

    Parameters
    ----------
    argv : Sequence[str] or None, optional
        Command-line argument tokens; defaults to ``sys.argv[1:]`` when ``None``.

    Returns
    -------
    int
        Process exit code: ``0`` on success, ``1`` on runtime error, ``2`` on
        invalid command-line arguments.
    """
    parser = build_parser()
    try:
        args = parser.parse_args(list(argv) if argv is not None else None)
        if args.steps < 1:
            parser.error(f"--steps must be >= 1, got {args.steps}.")
    except SystemExit as exc:
        return int(exc.code) if isinstance(exc.code, int) else 0

    t_start_s = time.perf_counter()
    out_dir = Path(args.out_dir)

    densities: tuple[str, ...] = (
        config.ORDERED_DENSITIES
        if args.density == config.DENSITY_ALL
        else (args.density,)
    )
    environments: tuple[str, ...] = (
        config.VALID_ENVIRONMENTS
        if args.environment == config.ENV_ALL
        else (args.environment,)
    )

    n_metrics_written = 0
    n_links_written = 0
    figure_paths: list[Path] = []

    try:
        if not args.visualize_only:
            for env in environments:
                env_out_dir = _resolve_env_out_dir(
                    base_out_dir=out_dir,
                    environment_arg=args.environment,
                    current_env=env,
                )
                for density_level in densities:
                    for _ in sim.iter_simulation_steps(
                        seed=args.seed,
                        density_level=density_level,
                        environment=env,
                        n_steps=args.steps,
                        out_dir=env_out_dir,
                        mode=args.mode,
                    ):
                        pass
                    n_metrics_written += 1
                    n_links_written += 1

        primary_env = (
            config.ENV_URBAN
            if args.environment == config.ENV_ALL
            else args.environment
        )

        if args.density == config.DENSITY_ALL:
            figure_paths.extend(
                visualize.render_all_figures(
                    out_dir=out_dir,
                    seed=args.seed,
                    mode=args.mode,
                    environment=primary_env,
                )
            )
            if args.environment == config.ENV_ALL:
                figure_paths.append(
                    visualize.plot_environment_comparison(
                        out_dir=out_dir,
                        density_levels=config.ORDERED_DENSITIES,
                        mode=args.mode,
                        seed=args.seed,
                    )
                )
        else:
            figure_paths.append(
                visualize.plot_mean_degree_timeseries(
                    out_dir=out_dir,
                    density_levels=(args.density,),
                    mode=args.mode,
                    environment=primary_env,
                    seed=args.seed,
                )
            )
            figure_paths.append(
                visualize.animate_topology(
                    out_dir=out_dir,
                    seed=args.seed,
                    density_level=args.density,
                    mode=args.mode,
                    environment=primary_env,
                )
            )
    except (FileNotFoundError, ValueError, RuntimeError, OSError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    elapsed_s = time.perf_counter() - t_start_s
    print(
        f"Wrote {n_metrics_written} metrics.csv, {n_links_written} links.csv, "
        f"{len(figure_paths)} figures to {args.out_dir} in {elapsed_s:.2f} s"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
