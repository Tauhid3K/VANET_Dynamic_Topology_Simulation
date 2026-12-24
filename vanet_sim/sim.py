"""Shared deterministic simulation step loop for CLI runs and GIF replay.

Single source of truth for the per-step loop; visualize.py re-runs this to
render the GIF and asserts active_links match the saved CSV.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import nullcontext
from pathlib import Path
from typing import NamedTuple

import numpy as np

from vanet_sim import config
from vanet_sim.metrics import MetricsWriter, _resolve_contained_path
from vanet_sim.mobility import Road
from vanet_sim.topology import TopologyManager


class StepSnapshot(NamedTuple):
    """Per-timestep state yielded by ``iter_simulation_steps``.

    Attributes
    ----------
    step : int
        Current 1-based simulation step index.
    road : Road
        Active ``Road`` instance after ``road.step()``.
    topology_manager : TopologyManager
        Active ``TopologyManager`` instance after ``topology_manager.update(step)``.
    update_result : dict[str, int | float]
        Per-step metrics dictionary (``mean_link_duration_s`` in seconds, s).
    """

    step: int
    road: Road
    topology_manager: TopologyManager
    update_result: dict[str, int | float]


# Single source of truth for the per-step loop; visualize.py re-runs this to render the GIF and asserts active_links match the saved CSV.
def iter_simulation_steps(
    seed: int,
    density_level: str = config.DEFAULT_DENSITY,
    environment: str = config.DEFAULT_ENVIRONMENT,
    n_steps: int = config.DEFAULT_STEPS,
    out_dir: str | Path | None = None,
    mode: str = config.DEFAULT_MODE,
    link_nlos_persistence_k: int = config.LINK_NLOS_PERSISTENCE_K,
    los_decay_multiplier: float = config.LOS_DECAY_MULTIPLIER,
) -> Iterator[StepSnapshot]:
    """Yield one deterministic simulation step at a time, optionally persisting CSVs.

    Seeding convention: a single ``numpy.random.default_rng(seed)`` generator
    is shared by ``Road`` (constructed first) and ``TopologyManager``; each
    timestep ``step = 1..n_steps`` (of duration ``config.DT_S`` seconds) calls
    ``road.step()`` followed by ``topology_manager.update(step=step)``.

    When ``out_dir`` is provided, ``out_dir/<density_level>/metrics.csv`` and
    ``out_dir/<density_level>/links.csv`` are written during the run and open
    links are right-censored at ``final_step = n_steps`` upon normal loop
    completion. When ``out_dir`` is ``None``, the identical RNG and step
    sequence executes in memory without file writes.

    Parameters
    ----------
    seed : int
        Seed initializing the explicit ``numpy.random.Generator``.
    density_level : str, optional
        Traffic density regime in ``{"low", "medium", "high"}``.
    environment : str, optional
        Propagation environment in ``{"urban", "highway"}``.
    n_steps : int, optional
        Total discrete simulation steps (each ``config.DT_S`` seconds, >= 1).
    out_dir : str or Path or None, optional
        Output directory root for ``<density_level>/metrics.csv`` and
        ``links.csv``, or ``None`` for read-only replay.
    mode : str, optional
        Mobility mode in ``{"idm", "debug"}``.

    Yields
    ------
    StepSnapshot
        ``(step, road, topology_manager, update_result)`` after each timestep.
    """
    if n_steps < 1:
        raise ValueError(f"n_steps must be >= 1, got {n_steps!r}.")

    links_csv_path: Path | None = None
    writer_cm: MetricsWriter | nullcontext[None]
    if out_dir is not None:
        links_csv_path = _resolve_contained_path(
            out_dir=out_dir,
            filename=Path(density_level) / config.LINKS_CSV_FILENAME,
        )
        writer_cm = MetricsWriter(
            out_dir=out_dir,
            filename=f"{density_level}/{config.METRICS_CSV_FILENAME}",
        )
    else:
        writer_cm = nullcontext(None)

    rng = np.random.default_rng(seed)
    road = Road(rng=rng, density_level=density_level, mode=mode)
    topology_manager = TopologyManager(
        rng=rng,
        environment=environment,
        road=road,
        links_csv_path=links_csv_path,
        link_nlos_persistence_k=link_nlos_persistence_k,
        los_decay_multiplier=los_decay_multiplier,
    )

    completed_all_steps = False
    with writer_cm as metrics_writer:
        try:
            for step in range(1, n_steps + 1):
                road.step()
                update_result = topology_manager.update(step=step)
                if metrics_writer is not None:
                    time_s = float(step) * config.DT_S
                    metrics_writer.record_step(
                        step=step,
                        time_s=time_s,
                        density_level=density_level,
                        update_result=update_result,
                    )
                yield StepSnapshot(
                    step=step,
                    road=road,
                    topology_manager=topology_manager,
                    update_result=update_result,
                )
            completed_all_steps = True
        finally:
            if completed_all_steps and out_dir is not None:
                topology_manager.flush(final_step=n_steps)
