"""Regression test isolating density-driven link breaks at fixed vehicle speed."""

from __future__ import annotations

import numpy as np

from vanet_sim import config
from vanet_sim.mobility import Road
from vanet_sim.topology import TopologyManager


def test_density_sweep_monotone_link_breaks() -> None:
    """At fixed 25.0 m/s speed (zero relative velocity) in urban clutter, link breaks must strictly increase with density."""
    assert config.DEBUG_CONSTANT_SPEED_MPS == 25.0

    breaks_by_density: dict[str, int] = {}
    mean_duration_s_by_density: dict[str, float] = {}
    mean_degree_by_density: dict[str, float] = {}

    for density_level in ("low", "medium", "high"):
        rng = np.random.default_rng(42)
        road = Road(rng=rng, density_level=density_level, mode="debug")
        tm = TopologyManager(rng=rng, environment="urban", road=road)

        cumulative_breaks = 0
        step_degrees: list[float] = []
        for step in range(1, 201):
            road.step()
            step_metrics = tm.update(step=step)
            cumulative_breaks += int(step_metrics["link_breaks"])
            step_degrees.append(float(step_metrics["mean_degree"]))

        breaks_by_density[density_level] = cumulative_breaks
        mean_duration_s_by_density[density_level] = tm.cumulative_mean_link_duration_s
        mean_degree_by_density[density_level] = float(np.mean(step_degrees))

    summary_parts = [
        (
            f"{lvl}: breaks={breaks_by_density[lvl]}, "
            f"closed_mean_duration_s={mean_duration_s_by_density[lvl]:.4f}s, "
            f"mean_degree={mean_degree_by_density[lvl]:.3f}"
        )
        for lvl in ("low", "medium", "high")
    ]
    print("Fixed-speed 200-step urban cross-check (seed=42) | " + " | ".join(summary_parts))

    assert breaks_by_density["low"] > 0
    assert breaks_by_density["medium"] > 0
    assert breaks_by_density["high"] > 0
    assert (
        breaks_by_density["low"]
        < breaks_by_density["medium"]
        < breaks_by_density["high"]
    )
    assert (
        mean_duration_s_by_density["low"]
        > mean_duration_s_by_density["medium"]
        > mean_duration_s_by_density["high"]
    )
