"""Presentation figures and topology animation built from saved CSV artifacts.

Artifact layout read by this module (written by ``vanet_sim.sim``):

    out_dir/<density_level>/metrics.csv
    out_dir/<density_level>/links.csv

Figures are written to ``out_dir`` root. All file writes are confined to
``out_dir``. Figures use object-oriented ``matplotlib.figure.Figure`` instances
(no pyplot global figure registry).
"""

from __future__ import annotations

import logging
import math
from pathlib import Path
from typing import Sequence

from matplotlib.animation import PillowWriter
from matplotlib.collections import LineCollection
from matplotlib.figure import Figure
import numpy as np
import pandas as pd

from vanet_sim import config
from vanet_sim.metrics import _resolve_contained_path
from vanet_sim.sim import iter_simulation_steps

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Artifact loading & subtitle helpers
# ---------------------------------------------------------------------------


def _artifact_path(out_dir: str | Path, density_level: str, filename: str) -> Path:
    """Return the contained path ``out_dir/<density_level>/<filename>``."""
    return _resolve_contained_path(
        out_dir=out_dir, filename=Path(density_level) / filename
    )


def load_metrics(out_dir: str | Path, density_level: str) -> pd.DataFrame:
    """Load ``out_dir/<density_level>/metrics.csv`` and validate its columns.

    Parameters
    ----------
    out_dir : str or Path
        Output directory root.
    density_level : str
        Density subdirectory name.

    Returns
    -------
    pandas.DataFrame
        Per-step metrics (``time_s`` and ``mean_link_duration_s`` in seconds).
    """
    csv_path = _artifact_path(out_dir, density_level, config.METRICS_CSV_FILENAME)
    if not csv_path.is_file():
        raise FileNotFoundError(f"Missing metrics artifact: {csv_path}")
    metrics_df = pd.read_csv(csv_path)
    if tuple(metrics_df.columns) != config.METRICS_CSV_COLUMNS:
        raise ValueError(
            f"{csv_path} columns {tuple(metrics_df.columns)} do not match "
            f"contract {config.METRICS_CSV_COLUMNS}."
        )
    if metrics_df.empty:
        raise ValueError(f"{csv_path} contains no step rows.")
    return metrics_df


def load_links(out_dir: str | Path, density_level: str) -> pd.DataFrame:
    """Load ``out_dir/<density_level>/links.csv`` and validate its columns.

    Parameters
    ----------
    out_dir : str or Path
        Output directory root.
    density_level : str
        Density subdirectory name.

    Returns
    -------
    pandas.DataFrame
        Link records (``duration_s`` in seconds, ``mean_rx_dbm`` in dBm).
    """
    csv_path = _artifact_path(out_dir, density_level, config.LINKS_CSV_FILENAME)
    if not csv_path.is_file():
        raise FileNotFoundError(f"Missing links artifact: {csv_path}")
    links_df = pd.read_csv(csv_path)
    if tuple(links_df.columns) != config.LINKS_CSV_COLUMNS:
        raise ValueError(
            f"{csv_path} columns {tuple(links_df.columns)} do not match "
            f"contract {config.LINKS_CSV_COLUMNS}."
        )
    return links_df


def closed_link_durations_s(links_df: pd.DataFrame, closed_count: int) -> np.ndarray:
    """Return durations (s) of the ``closed_count`` links that closed during the run.

    ``TopologyManager`` appends genuinely broken links across steps ``1..final_step``
    before ``flush(final_step)`` appends end-of-run right-censored active links,
    so ``links_df.iloc[:closed_count]`` selects the exact closed-link population
    whose mean is reported in ``metrics.csv`` ``mean_link_duration_s``.

    Parameters
    ----------
    links_df : pandas.DataFrame
        Link records loaded from ``links.csv``.
    closed_count : int
        Total closed links ``int(metrics_df["link_breaks"].sum())``.

    Returns
    -------
    numpy.ndarray
        Closed-link durations in seconds (s).
    """
    if closed_count < 0:
        raise ValueError(f"closed_count must be >= 0, got {closed_count!r}.")
    return links_df.iloc[:closed_count]["duration_s"].to_numpy(dtype=float)


def _format_run_subtitle(
    n_steps: int,
    mode: str,
    environment: str,
    seed: int,
    density_levels: Sequence[str],
    vehicle_counts_by_level: dict[str, int],
) -> str:
    """Format a compact run-configuration subtitle string for figure footers."""
    mode_label = "IDM" if mode == config.MODE_IDM else f"fixed-speed ({mode})"
    counts_str = "/".join(str(vehicle_counts_by_level[lvl]) for lvl in density_levels)
    levels_str = "/".join(density_levels)
    return (
        f"{n_steps}-step {mode_label}, {environment}, seed={seed}, "
        f"{counts_str} vehicles ({levels_str})"
    )


def _add_run_subtitle(fig: Figure, subtitle: str) -> None:
    """Place grey run-configuration subtitle centered along bottom edge of ``fig``."""
    fig.text(
        0.5,
        config.SUBTITLE_Y_POS,
        subtitle,
        ha="center",
        va="bottom",
        fontsize=config.SUBTITLE_FONTSIZE,
        color=config.SUBTITLE_COLOR,
    )


# ---------------------------------------------------------------------------
# Plot 1 — topology churn vs density
# ---------------------------------------------------------------------------


def plot_break_rate_vs_density(
    out_dir: str | Path,
    density_levels: Sequence[str] = config.ORDERED_DENSITIES,
    mode: str = config.DEFAULT_MODE,
    environment: str = config.DEFAULT_ENVIRONMENT,
    seed: int = config.DEFAULT_SEED,
) -> Path:
    """Write ``break_rate_vs_density.png``: total link breaks and mean degree per density.

    Top panel: total link breaks over the run (count). Bottom panel: run-mean
    node degree (links per vehicle). Shared categorical x-axis.

    Parameters
    ----------
    out_dir : str or Path
        Output directory root containing ``<density>/metrics.csv``.
    density_levels : Sequence[str], optional
        Ordered density labels to plot.
    mode : str, optional
        Mobility mode label shown in figure subtitle.
    environment : str, optional
        Propagation environment label shown in figure subtitle.
    seed : int, optional
        RNG seed shown in figure subtitle.

    Returns
    -------
    Path
        Path of the written PNG inside ``out_dir``.
    """
    total_breaks: list[int] = []
    mean_degrees: list[float] = []
    veh_counts: dict[str, int] = {}
    n_steps = 0
    for density_level in density_levels:
        metrics_df = load_metrics(out_dir, density_level)
        total_breaks.append(int(metrics_df["link_breaks"].sum()))
        mean_degrees.append(float(metrics_df["mean_degree"].mean()))
        veh_counts[density_level] = int(round(float(metrics_df["n_vehicles"].median())))
        n_steps = max(n_steps, int(metrics_df["step"].max()))

    bar_colors = [config.DENSITY_COLORS[lvl] for lvl in density_levels]
    x_positions = np.arange(len(density_levels))

    fig = Figure(figsize=(config.PLOT_FIG_WIDTH, config.BREAK_PLOT_FIG_HEIGHT))
    ax_breaks, ax_degree = fig.subplots(2, 1, sharex=True)

    bars_breaks = ax_breaks.bar(x_positions, total_breaks, color=bar_colors)
    ax_breaks.bar_label(
        bars_breaks, labels=[f"{val:,}" for val in total_breaks], padding=2
    )
    ax_breaks.set_ylabel("total link breaks (count)")
    ax_breaks.margins(y=0.15)

    bars_degree = ax_degree.bar(x_positions, mean_degrees, color=bar_colors)
    ax_degree.bar_label(
        bars_degree, labels=[f"{val:.2f}" for val in mean_degrees], padding=2
    )
    ax_degree.set_ylabel("mean node degree (links/vehicle)")
    ax_degree.set_xticks(x_positions, labels=list(density_levels))
    ax_degree.set_xlabel("vehicle density level")
    ax_degree.margins(y=0.15)

    fig.suptitle("Topology churn vs vehicle density")
    _add_run_subtitle(
        fig,
        _format_run_subtitle(
            n_steps=n_steps,
            mode=mode,
            environment=environment,
            seed=seed,
            density_levels=density_levels,
            vehicle_counts_by_level=veh_counts,
        ),
    )
    fig.tight_layout(rect=config.BREAK_PLOT_LAYOUT_RECT)

    target_path = _resolve_contained_path(out_dir, config.BREAK_RATE_PLOT_FILENAME)
    fig.savefig(target_path, dpi=config.PLOT_DPI)
    logger.info("Wrote %s", target_path)
    return target_path


# ---------------------------------------------------------------------------
# Plot 2 — duration histogram, low vs high, overlaid
# ---------------------------------------------------------------------------


def _duration_bin_edges_s(pooled_durations_s: np.ndarray) -> np.ndarray:
    """Return bin edges (s) aligned to multiples of ``DT_S``, capped at ``HISTOGRAM_BINS`` bins."""
    dt_s = config.DT_S
    upper_s = float(np.quantile(pooled_durations_s, config.HISTOGRAM_UPPER_QUANTILE))
    n_dt_bins = max(1, int(math.ceil(upper_s / dt_s)))
    merge_factor = max(1, int(math.ceil(n_dt_bins / config.HISTOGRAM_BINS)))
    bin_width_s = merge_factor * dt_s
    n_bins = int(math.ceil(n_dt_bins / merge_factor))
    # Durations are integer multiples of DT_S; offset edges by half a step so each multiple sits inside a bin.
    first_edge_s = 0.5 * dt_s
    return first_edge_s + bin_width_s * np.arange(n_bins + 1)


def plot_duration_histogram_low_vs_high(
    out_dir: str | Path,
    low_level: str = config.DENSITY_LOW,
    high_level: str = config.DENSITY_HIGH,
    mode: str = config.DEFAULT_MODE,
    environment: str = config.DEFAULT_ENVIRONMENT,
    seed: int = config.DEFAULT_SEED,
) -> Path:
    """Write ``duration_histogram_low_vs_high.png``: overlaid closed-link duration histograms.

    Both histograms share identical bin edges and are normalized to the
    fraction of closed links per bin. Dashed vertical lines mark each density's
    closed-only cumulative mean duration (s) from the final ``metrics.csv`` row.

    Parameters
    ----------
    out_dir : str or Path
        Output directory root containing ``<density>/metrics.csv`` and ``links.csv``.
    low_level : str, optional
        Density label drawn in blue.
    high_level : str, optional
        Density label drawn in red.
    mode : str, optional
        Mobility mode label shown in figure subtitle.
    environment : str, optional
        Propagation environment label shown in figure subtitle.
    seed : int, optional
        RNG seed shown in figure subtitle.

    Returns
    -------
    Path
        Path of the written PNG inside ``out_dir``.
    """
    durations_by_level_s: dict[str, np.ndarray] = {}
    mean_by_level_s: dict[str, float] = {}
    veh_counts: dict[str, int] = {}
    n_steps = 0
    compared_levels = (low_level, high_level)

    for density_level in compared_levels:
        metrics_df = load_metrics(out_dir, density_level)
        links_df = load_links(out_dir, density_level)
        final_step = int(metrics_df["step"].max())
        n_steps = max(n_steps, final_step)
        veh_counts[density_level] = int(round(float(metrics_df["n_vehicles"].median())))
        closed_count = int(metrics_df["link_breaks"].sum())
        durations_s = closed_link_durations_s(links_df, closed_count)
        if durations_s.size == 0:
            raise ValueError(
                f"No closed links for density {density_level!r}; cannot plot histogram."
            )
        durations_by_level_s[density_level] = durations_s
        mean_by_level_s[density_level] = float(
            metrics_df["mean_link_duration_s"].iloc[-1]
        )

    pooled_s = np.concatenate(list(durations_by_level_s.values()))
    edges_s = _duration_bin_edges_s(pooled_s)
    top_edge_s = float(edges_s[-1])
    fold_value_s = float(np.nextafter(top_edge_s, -np.inf))

    fig = Figure(figsize=(config.PLOT_FIG_WIDTH, config.PLOT_FIG_HEIGHT))
    ax = fig.subplots()
    for density_level in compared_levels:
        durations_s = np.minimum(durations_by_level_s[density_level], fold_value_s)
        weights = np.full(durations_s.shape, 1.0 / float(durations_s.size))
        color = config.DENSITY_COLORS[density_level]
        ax.hist(
            durations_s,
            bins=edges_s,
            weights=weights,
            color=color,
            alpha=config.HISTOGRAM_ALPHA,
            label=f"{density_level} (n = {durations_s.size:,} closed links)",
        )
        mean_s = mean_by_level_s[density_level]
        ax.axvline(
            mean_s,
            color=color,
            linestyle="--",
            label=f"{density_level} mean {mean_s:.2f} s",
        )

    ax.set_xlabel(
        f"link duration (s); last bin includes durations >= {edges_s[-2]:.2f} s"
    )
    ax.set_ylabel("fraction of closed links")
    ax.set_title("Link duration distribution shifts left with density")
    ax.legend()
    _add_run_subtitle(
        fig,
        _format_run_subtitle(
            n_steps=n_steps,
            mode=mode,
            environment=environment,
            seed=seed,
            density_levels=compared_levels,
            vehicle_counts_by_level=veh_counts,
        ),
    )
    fig.tight_layout(rect=config.SINGLE_PANEL_LAYOUT_RECT)

    target_path = _resolve_contained_path(out_dir, config.DURATION_HIST_PLOT_FILENAME)
    fig.savefig(target_path, dpi=config.PLOT_DPI)
    logger.info("Wrote %s", target_path)
    return target_path


# ---------------------------------------------------------------------------
# Plot 3 — mean degree time series
# ---------------------------------------------------------------------------


def plot_mean_degree_timeseries(
    out_dir: str | Path,
    density_levels: Sequence[str] = config.ORDERED_DENSITIES,
    mode: str = config.DEFAULT_MODE,
    environment: str = config.DEFAULT_ENVIRONMENT,
    seed: int = config.DEFAULT_SEED,
) -> Path:
    """Write ``mean_degree_timeseries.png``: mean node degree vs time per density.

    Dotted horizontal reference lines mark each density's run-mean degree
    (links per vehicle), computed from the same ``metrics.csv``.

    Parameters
    ----------
    out_dir : str or Path
        Output directory root containing ``<density>/metrics.csv``.
    density_levels : Sequence[str], optional
        Ordered density labels to plot.
    mode : str, optional
        Mobility mode label shown in figure subtitle.
    environment : str, optional
        Propagation environment label shown in figure subtitle.
    seed : int, optional
        RNG seed shown in figure subtitle.

    Returns
    -------
    Path
        Path of the written PNG inside ``out_dir``.
    """
    fig = Figure(figsize=(config.PLOT_FIG_WIDTH, config.PLOT_FIG_HEIGHT))
    ax = fig.subplots()
    veh_counts: dict[str, int] = {}
    n_steps = 0

    for density_level in density_levels:
        metrics_df = load_metrics(out_dir, density_level)
        veh_counts[density_level] = int(round(float(metrics_df["n_vehicles"].median())))
        n_steps = max(n_steps, int(metrics_df["step"].max()))
        color = config.DENSITY_COLORS[density_level]
        run_mean_degree = float(metrics_df["mean_degree"].mean())
        ax.plot(
            metrics_df["time_s"].to_numpy(),
            metrics_df["mean_degree"].to_numpy(),
            color=color,
            label=density_level,
        )
        ax.axhline(
            run_mean_degree,
            color=color,
            linestyle=":",
            label=f"{density_level} mean {run_mean_degree:.2f}",
        )

    ax.set_xlabel("time (s)")
    ax.set_ylabel("mean node degree (links/vehicle)")
    ax.set_title("Mean node degree is stable and distinct across density levels")
    ax.legend(
        loc="upper center",
        bbox_to_anchor=config.TIMESERIES_LEGEND_ANCHOR,
        ncol=len(density_levels),
    )
    _add_run_subtitle(
        fig,
        _format_run_subtitle(
            n_steps=n_steps,
            mode=mode,
            environment=environment,
            seed=seed,
            density_levels=density_levels,
            vehicle_counts_by_level=veh_counts,
        ),
    )
    fig.tight_layout(rect=config.TIMESERIES_LAYOUT_RECT)

    target_path = _resolve_contained_path(out_dir, config.DEGREE_TS_PLOT_FILENAME)
    fig.savefig(target_path, dpi=config.PLOT_DPI)
    logger.info("Wrote %s", target_path)
    return target_path


# ---------------------------------------------------------------------------
# Plot 4 — topology animation
# ---------------------------------------------------------------------------


def _link_arc_segments(
    x_a_m: float,
    y_a: float,
    x_b_m: float,
    y_b: float,
) -> np.ndarray:
    """Return an (ANIM_ARC_POINTS, 2) polyline arcing above the lanes between two vehicles."""
    t_vals = np.linspace(0.0, 1.0, config.ANIM_ARC_POINTS)
    arc_height = config.ANIM_ARC_HEIGHT_PER_M * abs(x_b_m - x_a_m)
    xs_m = x_a_m + (x_b_m - x_a_m) * t_vals
    ys = y_a + (y_b - y_a) * t_vals + arc_height * np.sin(np.pi * t_vals)
    return np.column_stack([xs_m, ys])


def animate_topology(
    out_dir: str | Path,
    seed: int,
    density_level: str = config.ANIMATION_DEFAULT_DENSITY,
    mode: str = config.DEFAULT_MODE,
    environment: str = config.DEFAULT_ENVIRONMENT,
    duration_s: float = config.ANIMATION_DURATION_S,
    stride_steps: int = config.ANIMATION_STRIDE_STEPS,
    fps: int = config.ANIMATION_FPS,
) -> Path:
    """Write ``topology.gif``: vehicles (colored by lane) and active links over time.

    Vehicle positions are not stored in the CSV artifacts, so the first
    ``duration_s`` seconds are replayed deterministically from ``seed`` via
    ``vanet_sim.sim.iter_simulation_steps``. Every replayed step's
    ``active_links`` is checked against the saved
    ``out_dir/<density_level>/metrics.csv``; any mismatch raises, so the
    animation is guaranteed to show the saved run.

    Parameters
    ----------
    out_dir : str or Path
        Output directory root containing ``<density_level>/metrics.csv``.
    seed : int
        Seed used for the saved run.
    density_level : str, optional
        Density level to animate.
    mode : str, optional
        Mobility mode used for the saved run.
    environment : str, optional
        Propagation environment used for the saved run.
    duration_s : float, optional
        Simulated time to animate in seconds (s).
    stride_steps : int, optional
        Draw one frame every ``stride_steps`` steps.
    fps : int, optional
        GIF playback frame rate (frames per second).

    Returns
    -------
    Path
        Path of the written GIF inside ``out_dir``.
    """
    if stride_steps < 1:
        raise ValueError(f"stride_steps must be >= 1, got {stride_steps!r}.")
    requested_steps = max(1, int(round(duration_s / config.DT_S)))
    metrics_df = load_metrics(out_dir, density_level)
    saved_active_by_step = dict(
        zip(metrics_df["step"].astype(int), metrics_df["active_links"].astype(int))
    )
    n_steps = min(max(saved_active_by_step), requested_steps)

    target_path = _resolve_contained_path(out_dir, config.TOPOLOGY_GIF_FILENAME)
    fig = Figure(figsize=(config.ANIM_FIG_WIDTH, config.ANIM_FIG_HEIGHT))
    ax = fig.subplots()
    fig.subplots_adjust(**config.ANIM_SUBPLOT_ADJUST)
    writer = PillowWriter(fps=fps)
    y_top = (
        config.NUM_LANES - 1
    ) + config.ANIM_ARC_HEIGHT_PER_M * config.ANIM_MAX_ARC_SPAN_M

    frames_written = 0
    writer.setup(fig, str(target_path), dpi=config.ANIM_DPI)
    for step, road, topology_manager, update_result in iter_simulation_steps(
        seed=seed,
        density_level=density_level,
        environment=environment,
        n_steps=n_steps,
        out_dir=None,
        mode=mode,
    ):
        saved_active_links = saved_active_by_step.get(step)
        if saved_active_links != int(update_result["active_links"]):
            raise RuntimeError(
                f"Replay mismatch at step {step}: replayed active_links="
                f"{update_result['active_links']}, saved={saved_active_links}. "
                "Check seed/mode/environment match the saved run."
            )
        should_draw = (step % stride_steps == 0) or (
            n_steps < stride_steps and step == n_steps
        )
        if not should_draw:
            continue

        ax.cla()
        positions = {
            veh.veh_id: (veh.x_m, float(veh.lane_index)) for veh in road.vehicles
        }
        segments = [
            _link_arc_segments(*positions[veh_a], *positions[veh_b])
            for (veh_a, veh_b) in topology_manager.active_links
        ]
        ax.add_collection(
            LineCollection(
                segments,
                colors=config.ANIM_LINK_COLOR,
                linewidths=config.ANIM_LINK_LINEWIDTH,
                alpha=config.ANIM_LINK_ALPHA,
                zorder=1,
            )
        )
        for lane_index in range(road.num_lanes):
            lane_xs_m = [
                veh.x_m for veh in road.vehicles if veh.lane_index == lane_index
            ]
            ax.scatter(
                lane_xs_m,
                [lane_index] * len(lane_xs_m),
                s=config.ANIM_DOT_SIZE,
                color=config.LANE_COLORS[lane_index % len(config.LANE_COLORS)],
                label=f"lane {lane_index}",
                zorder=2,
            )
        ax.set_xlim(config.ROAD_ORIGIN_M, road.road_length_m)
        ax.set_ylim(-config.ANIM_Y_MARGIN, y_top)
        ax.set_yticks(
            range(road.num_lanes),
            labels=[f"lane {i}" for i in range(road.num_lanes)],
        )
        ax.set_xlabel("longitudinal position (m)")
        ax.set_title(
            f"V2V topology: {density_level} density, {environment}, seed {seed}"
        )
        ax.text(
            0.01,
            0.97,
            (
                f"t = {step * config.DT_S:.2f} s | "
                f"active_links = {int(update_result['active_links'])} | "
                f"degree = {float(update_result['mean_degree']):.2f}"
            ),
            transform=ax.transAxes,
            va="top",
            ha="left",
        )
        ax.legend(loc="upper right")
        writer.grab_frame()
        frames_written += 1
    writer.finish()

    logger.info("Wrote %s (%d frames)", target_path, frames_written)
    return target_path


# ---------------------------------------------------------------------------
# Plot 5 — environment comparison (urban vs highway)
# ---------------------------------------------------------------------------


def load_environment_metrics(
    out_dir: str | Path,
    environment: str,
    density_level: str,
) -> pd.DataFrame:
    """Load ``metrics.csv`` for ``(environment, density_level)`` inside ``out_dir``.

    Checks ``out_dir/<environment>/<density_level>/metrics.csv`` first, and for
    ``"urban"`` falls back to ``out_dir/<density_level>/metrics.csv``.

    Parameters
    ----------
    out_dir : str or Path
        Output directory root.
    environment : str
        Propagation environment (``"urban"`` or ``"highway"``).
    density_level : str
        Traffic density label (``"low"``, ``"medium"``, ``"high"``).

    Returns
    -------
    pandas.DataFrame
        Validated per-step metrics DataFrame (``time_s`` and
        ``mean_link_duration_s`` in seconds, s).
    """
    env_Scoped_path = _resolve_contained_path(
        out_dir=out_dir,
        filename=Path(environment) / density_level / config.METRICS_CSV_FILENAME,
    )
    if env_Scoped_path.is_file():
        metrics_df = pd.read_csv(env_Scoped_path)
        if tuple(metrics_df.columns) != config.METRICS_CSV_COLUMNS:
            raise ValueError(
                f"{env_Scoped_path} columns {tuple(metrics_df.columns)} do not match "
                f"contract {config.METRICS_CSV_COLUMNS}."
            )
        if metrics_df.empty:
            raise ValueError(f"{env_Scoped_path} contains no step rows.")
        return metrics_df

    if environment == config.ENV_URBAN:
        return load_metrics(out_dir, density_level)

    raise FileNotFoundError(f"Missing environment metrics artifact: {env_Scoped_path}")


def plot_environment_comparison(
    out_dir: str | Path,
    density_levels: Sequence[str] = config.ORDERED_DENSITIES,
    mode: str = config.DEFAULT_MODE,
    seed: int = config.DEFAULT_SEED,
) -> Path:
    """Write ``environment_comparison.png``: urban vs highway mean degree across densities.

    Plots both propagation environments on a single axes across categorical
    density levels ``(low, medium, high)`` to illustrate the second axis of
    ``p_los(density, environment)``.

    Parameters
    ----------
    out_dir : str or Path
        Output directory root containing both urban and highway ``metrics.csv``
        artifacts for every density level.
    density_levels : Sequence[str], optional
        Ordered density labels on the x-axis.
    mode : str, optional
        Mobility mode label shown in figure subtitle.
    seed : int, optional
        RNG seed shown in figure subtitle.

    Returns
    -------
    Path
        Path of the written PNG inside ``out_dir``.
    """
    x_positions = np.arange(len(density_levels))
    veh_counts: dict[str, int] = {}
    n_steps = 0
    degrees_by_env: dict[str, list[float]] = {
        config.ENV_HIGHWAY: [],
        config.ENV_URBAN: [],
    }

    for env in (config.ENV_HIGHWAY, config.ENV_URBAN):
        for density_level in density_levels:
            metrics_df = load_environment_metrics(out_dir, env, density_level)
            degrees_by_env[env].append(float(metrics_df["mean_degree"].mean()))
            veh_counts[density_level] = int(
                round(float(metrics_df["n_vehicles"].median()))
            )
            n_steps = max(n_steps, int(metrics_df["step"].max()))

    fig = Figure(figsize=(config.PLOT_FIG_WIDTH, config.PLOT_FIG_HEIGHT))
    ax = fig.subplots()

    for env in (config.ENV_HIGHWAY, config.ENV_URBAN):
        y_vals = degrees_by_env[env]
        color = config.ENV_COLORS[env]
        marker = config.ENV_MARKERS[env]
        ax.plot(
            x_positions,
            y_vals,
            color=color,
            marker=marker,
            label=env,
        )
        offset_pts = 8 if env == config.ENV_HIGHWAY else -14
        for x_idx, deg_val in enumerate(y_vals):
            ax.annotate(
                f"{deg_val:.2f}",
                (x_positions[x_idx], deg_val),
                textcoords="offset points",
                xytext=(0, offset_pts),
                ha="center",
                color=color,
            )

    ax.set_xticks(x_positions, labels=list(density_levels))
    ax.set_xlabel("vehicle density level")
    ax.set_ylabel("mean node degree (links/vehicle)")
    ax.set_title("Highway V2X sustains more links than urban V2X at equal density")
    ax.margins(y=0.18)
    ax.legend()

    _add_run_subtitle(
        fig,
        _format_run_subtitle(
            n_steps=n_steps,
            mode=mode,
            environment="urban vs highway",
            seed=seed,
            density_levels=density_levels,
            vehicle_counts_by_level=veh_counts,
        ),
    )
    fig.tight_layout(rect=config.SINGLE_PANEL_LAYOUT_RECT)

    target_path = _resolve_contained_path(out_dir, config.ENV_COMPARISON_PLOT_FILENAME)
    fig.savefig(target_path, dpi=config.PLOT_DPI)
    logger.info("Wrote %s", target_path)
    return target_path


# ---------------------------------------------------------------------------
# Plot 6 — mean link duration vs receiver NLOS persistence k
# ---------------------------------------------------------------------------


def plot_duration_vs_k(
    out_dir: str | Path,
    k_values: Sequence[int] = config.PERSISTENCE_K_SWEEP,
    density_level: str = config.DENSITY_HIGH,
    environment: str = config.ENV_URBAN,
    mode: str = config.MODE_IDM,
    n_steps: int = config.DEFAULT_STEPS,
    seed: int = config.DEFAULT_SEED,
) -> Path:
    """Write ``duration_vs_k.png``: closed-link mean duration (s) vs receiver NLOS persistence ``k``.

    Sweeps ``k`` across ``k_values`` (default ``{1, 2, 3, 5, 10}``) for a
    deterministic high-density urban run via ``iter_simulation_steps``,
    annotating the order-of-magnitude contrast with IETF RFC 9365 (~15-30 s).

    Parameters
    ----------
    out_dir : str or Path
        Output directory root inside which ``duration_vs_k.png`` is written.
    k_values : Sequence[int], optional
        Receiver NLOS persistence values ``k >= 1`` to sweep.
    density_level : str, optional
        Traffic density regime (defaults to ``"high"``).
    environment : str, optional
        Propagation environment (defaults to ``"urban"``).
    mode : str, optional
        Mobility mode (defaults to ``"idm"``).
    n_steps : int, optional
        Simulation steps per ``k`` value (defaults to ``600``).
    seed : int, optional
        RNG seed (defaults to ``42``).

    Returns
    -------
    Path
        Path of the written PNG inside ``out_dir``.
    """
    durations_s: list[float] = []
    n_veh = config.DENSITY_VEHICLE_COUNTS[density_level]

    for k_val in k_values:
        final_mean_s = 0.0
        for snap in iter_simulation_steps(
            seed=seed,
            density_level=density_level,
            environment=environment,
            n_steps=n_steps,
            out_dir=None,
            mode=mode,
            link_nlos_persistence_k=int(k_val),
        ):
            final_mean_s = float(snap.update_result["mean_link_duration_s"])
        durations_s.append(final_mean_s)

    fig = Figure(figsize=(config.PLOT_FIG_WIDTH, config.PLOT_FIG_HEIGHT))
    ax = fig.subplots()

    x_vals = [int(k_val) for k_val in k_values]
    line_color = config.DENSITY_COLORS[density_level]
    ax.plot(
        x_vals,
        durations_s,
        color=line_color,
        marker="o",
        label=f"{density_level} density ({environment})",
    )
    for k_val, dur_s in zip(x_vals, durations_s):
        ax.annotate(
            f"{dur_s:.2f} s",
            (k_val, dur_s),
            textcoords="offset points",
            xytext=(0, 8),
            ha="center",
            color=line_color,
        )

    if len(x_vals) >= 2:
        plateau_x = 0.5 * float(x_vals[-2] + x_vals[-1])
        plateau_y_s = 0.5 * float(durations_s[-2] + durations_s[-1])
        ax.annotate(
            "diminishing returns: fade-tolerance gains saturate by k~10,\nbut closure remains fade-dominated",
            xy=(plateau_x, plateau_y_s),
            xytext=(0, -36),
            textcoords="offset points",
            ha="center",
            va="top",
            fontsize=config.SUBTITLE_FONTSIZE,
            color=config.SUBTITLE_COLOR,
            arrowprops={"arrowstyle": "->", "color": config.SUBTITLE_COLOR, "lw": 0.9},
        )

    ax.text(
        0.98,
        0.10,
        "simulated 0.5-2.5 s vs IETF RFC 9365\norder-of-magnitude estimate ~15-30 s (see DEFENSE.md)",
        transform=ax.transAxes,
        ha="right",
        va="bottom",
        fontsize=config.SUBTITLE_FONTSIZE,
        color=config.SUBTITLE_COLOR,
        bbox={
            "facecolor": "white",
            "alpha": 0.9,
            "edgecolor": "lightgrey",
            "boxstyle": "round,pad=0.35",
        },
    )

    ax.set_xticks(x_vals)
    y_upper_s = max(durations_s) * 1.28 if durations_s else 1.0
    ax.set_ylim(0.0, y_upper_s)
    ax.set_xlabel("receiver NLOS persistence k (consecutive steps)")
    ax.set_ylabel("mean closed-link duration (s)")
    ax.set_title("Link duration rises with receiver NLOS persistence k")
    ax.legend(loc="upper left")

    mode_label = "IDM" if mode == config.MODE_IDM else f"fixed-speed ({mode})"
    k_str = ",".join(str(k_val) for k_val in x_vals)
    _add_run_subtitle(
        fig,
        (
            f"{n_steps}-step {mode_label}, {environment}, seed={seed}, "
            f"{n_veh} vehicles ({density_level}), k in {{{k_str}}}"
        ),
    )
    fig.tight_layout(rect=config.SINGLE_PANEL_LAYOUT_RECT)

    target_path = _resolve_contained_path(out_dir, config.DURATION_VS_K_PLOT_FILENAME)
    fig.savefig(target_path, dpi=config.PLOT_DPI)
    logger.info("Wrote %s", target_path)
    return target_path


# ---------------------------------------------------------------------------
# Plot 7 — three-panel side-by-side topology comparison GIF
# ---------------------------------------------------------------------------


def _load_or_create_panel_metrics(
    out_dir: str | Path,
    density_level: str,
    persistence_k: int,
    seed: int,
    environment: str,
    mode: str,
    n_steps: int,
) -> pd.DataFrame:
    """Load saved ``metrics.csv`` for ``(density_level, persistence_k)`` inside ``out_dir``.

    For ``k == 1``, loads ``out_dir/<density_level>/metrics.csv``. For ``k > 1``,
    loads ``out_dir/k<k>/<density_level>/metrics.csv``, generating it first via
    ``iter_simulation_steps`` only if it is not already saved on disk.
    """
    if persistence_k == 1:
        return load_metrics(out_dir, density_level)

    k_subdir = _resolve_contained_path(out_dir, f"k{persistence_k}")
    k_metrics_path = _resolve_contained_path(
        out_dir,
        Path(f"k{persistence_k}") / density_level / config.METRICS_CSV_FILENAME,
    )
    if not k_metrics_path.is_file():
        for _ in iter_simulation_steps(
            seed=seed,
            density_level=density_level,
            environment=environment,
            n_steps=n_steps,
            out_dir=k_subdir,
            mode=mode,
            link_nlos_persistence_k=persistence_k,
        ):
            pass

    metrics_df = pd.read_csv(k_metrics_path)
    if tuple(metrics_df.columns) != config.METRICS_CSV_COLUMNS:
        raise ValueError(
            f"{k_metrics_path} columns {tuple(metrics_df.columns)} do not match "
            f"contract {config.METRICS_CSV_COLUMNS}."
        )
    if metrics_df.empty:
        raise ValueError(f"{k_metrics_path} contains no step rows.")
    return metrics_df


def animate_topology_k_comparison(
    out_dir: str | Path,
    seed: int = config.DEFAULT_SEED,
    panel_specs: Sequence[tuple[str, int]] = config.K_COMP_PANEL_SPECS,
    mode: str = config.DEFAULT_MODE,
    environment: str = config.DEFAULT_ENVIRONMENT,
    duration_s: float = config.ANIMATION_DURATION_S,
    stride_steps: int = config.ANIMATION_STRIDE_STEPS,
    fps: int = config.ANIMATION_FPS,
) -> Path:
    """Write ``topology_k_comparison.gif``: lockstep multi-panel topology animation.

    Replays ``(low, k=1)``, ``(high, k=1)``, and ``(high, k=5)`` in lockstep on
    the same seed, time axis, and road geometry via ``iter_simulation_steps``,
    cross-checking ``active_links`` on every panel at every step against its
    saved ``metrics.csv`` inside ``out_dir``.

    Parameters
    ----------
    out_dir : str or Path
        Output directory root containing saved ``metrics.csv`` files.
    seed : int, optional
        Shared RNG seed across all panels (defaults to ``42``).
    panel_specs : Sequence[tuple[str, int]], optional
        Sequence of ``(density_level, link_nlos_persistence_k)`` panel pairs.
    mode : str, optional
        Mobility mode (defaults to ``"idm"``).
    environment : str, optional
        Propagation environment (defaults to ``"urban"``).
    duration_s : float, optional
        Simulated duration in seconds (s, defaults to ``60.0`` s).
    stride_steps : int, optional
        Frame subsampling stride in steps (defaults to ``5``).
    fps : int, optional
        Playback rate in frames per second (defaults to ``4``).

    Returns
    -------
    Path
        Path of the written ``topology_k_comparison.gif`` inside ``out_dir``.
    """
    if stride_steps < 1:
        raise ValueError(f"stride_steps must be >= 1, got {stride_steps!r}.")
    if not panel_specs:
        raise ValueError("panel_specs must be non-empty.")

    requested_steps = max(1, int(round(duration_s / config.DT_S)))

    # Load saved metrics for k=1 panels first to determine available step horizon
    saved_active_maps: list[dict[int, int]] = []
    max_steps_per_panel: list[int] = []
    base_metrics = load_metrics(out_dir, panel_specs[0][0])
    fallback_steps = max(requested_steps, int(base_metrics["step"].max()))

    for density_level, k_val in panel_specs:
        panel_df = _load_or_create_panel_metrics(
            out_dir=out_dir,
            density_level=density_level,
            persistence_k=k_val,
            seed=seed,
            environment=environment,
            mode=mode,
            n_steps=fallback_steps,
        )
        step_map = dict(
            zip(panel_df["step"].astype(int), panel_df["active_links"].astype(int))
        )
        saved_active_maps.append(step_map)
        max_steps_per_panel.append(max(step_map))

    n_steps = min(min(max_steps_per_panel), requested_steps)

    target_path = _resolve_contained_path(
        out_dir, config.TOPOLOGY_K_COMPARISON_GIF_FILENAME
    )
    fig = Figure(figsize=(config.K_COMP_ANIM_FIG_WIDTH, config.K_COMP_ANIM_FIG_HEIGHT))
    axes_raw = fig.subplots(1, len(panel_specs), sharey=True)
    axes_list = list(np.atleast_1d(axes_raw))
    fig.subplots_adjust(**config.K_COMP_ANIM_SUBPLOT_ADJUST)
    fig.suptitle("Density hurts connectivity; receiver persistence recovers it")
    _add_run_subtitle(
        fig,
        "same seed, same time axis, same road — only density and k differ",
    )

    writer = PillowWriter(fps=fps)
    y_top = (
        config.NUM_LANES - 1
    ) + config.ANIM_ARC_HEIGHT_PER_M * config.ANIM_MAX_ARC_SPAN_M

    panel_iterators = [
        iter_simulation_steps(
            seed=seed,
            density_level=density_level,
            environment=environment,
            n_steps=n_steps,
            out_dir=None,
            mode=mode,
            link_nlos_persistence_k=k_val,
        )
        for density_level, k_val in panel_specs
    ]

    frames_written = 0
    writer.setup(fig, str(target_path), dpi=config.ANIM_DPI)
    for snapshots in zip(*panel_iterators):
        step = snapshots[0].step
        for panel_idx, snap in enumerate(snapshots):
            density_level, k_val = panel_specs[panel_idx]
            saved_active = saved_active_maps[panel_idx].get(step)
            replayed_active = int(snap.update_result["active_links"])
            if saved_active != replayed_active:
                raise RuntimeError(
                    f"Replay mismatch on panel ({density_level}, k={k_val}) "
                    f"at step {step}: replayed active_links={replayed_active}, "
                    f"saved={saved_active}."
                )

        should_draw = (step % stride_steps == 0) or (
            n_steps < stride_steps and step == n_steps
        )
        if not should_draw:
            continue

        time_s = float(step) * config.DT_S
        num_lanes = snapshots[0].road.num_lanes
        for panel_idx, (ax, snap) in enumerate(zip(axes_list, snapshots)):
            density_level, k_val = panel_specs[panel_idx]
            road = snap.road
            tm = snap.topology_manager
            active_count = int(snap.update_result["active_links"])

            ax.cla()
            positions = {
                veh.veh_id: (veh.x_m, float(veh.lane_index))
                for veh in road.vehicles
            }
            segments = [
                _link_arc_segments(*positions[veh_a], *positions[veh_b])
                for (veh_a, veh_b) in tm.active_links
            ]
            ax.add_collection(
                LineCollection(
                    segments,
                    colors=config.ANIM_LINK_COLOR,
                    linewidths=config.ANIM_LINK_LINEWIDTH,
                    alpha=config.ANIM_LINK_ALPHA,
                    zorder=1,
                )
            )
            for lane_index in range(road.num_lanes):
                lane_xs_m = [
                    veh.x_m
                    for veh in road.vehicles
                    if veh.lane_index == lane_index
                ]
                ax.scatter(
                    lane_xs_m,
                    [lane_index] * len(lane_xs_m),
                    s=config.ANIM_DOT_SIZE,
                    color=config.LANE_COLORS[lane_index % len(config.LANE_COLORS)],
                    label=f"lane {lane_index}",
                    zorder=2,
                )
            ax.set_xlim(config.ROAD_ORIGIN_M, road.road_length_m)
            ax.set_ylim(-config.ANIM_Y_MARGIN, y_top)
            ax.set_xlabel("position (m)")
            pad_space = " " if density_level == config.DENSITY_LOW else ""
            ax.text(
                0.02,
                0.96,
                f"density={density_level}{pad_space} k={k_val}  t={time_s:.2f}s  links={active_count}",
                transform=ax.transAxes,
                va="top",
                ha="left",
                fontsize=config.SUBTITLE_FONTSIZE,
                bbox={"facecolor": "white", "alpha": 0.78, "edgecolor": "none", "pad": 1.5},
            )
            if panel_idx == len(panel_specs) - 1:
                ax.legend(loc="upper right", fontsize=config.SUBTITLE_FONTSIZE)

        axes_list[0].set_yticks(
            range(num_lanes),
            labels=[f"lane {i}" for i in range(num_lanes)],
        )
        writer.grab_frame()
        frames_written += 1
    writer.finish()

    logger.info("Wrote %s (%d frames)", target_path, frames_written)
    return target_path


def render_all_figures(
    out_dir: str | Path,
    seed: int,
    mode: str = config.DEFAULT_MODE,
    environment: str = config.DEFAULT_ENVIRONMENT,
    animation_density: str = config.ANIMATION_DEFAULT_DENSITY,
) -> list[Path]:
    """Render all four presentation artifacts from saved CSVs in ``out_dir``.

    Parameters
    ----------
    out_dir : str or Path
        Output directory root with ``<density>/metrics.csv`` and ``links.csv``
        for every level in ``config.ORDERED_DENSITIES``.
    seed : int
        Seed of the saved runs (used for subtitles and animation replay).
    mode : str, optional
        Mobility mode of the saved runs.
    environment : str, optional
        Propagation environment of the saved runs.
    animation_density : str, optional
        Density level to animate.

    Returns
    -------
    list[Path]
        Paths of the four written artifacts.
    """
    return [
        plot_break_rate_vs_density(
            out_dir, mode=mode, environment=environment, seed=seed
        ),
        plot_duration_histogram_low_vs_high(
            out_dir, mode=mode, environment=environment, seed=seed
        ),
        plot_mean_degree_timeseries(
            out_dir, mode=mode, environment=environment, seed=seed
        ),
        animate_topology(
            out_dir,
            seed=seed,
            density_level=animation_density,
            mode=mode,
            environment=environment,
        ),
    ]


# ---------------------------------------------------------------------------
# Plot 8 — p_los decay sensitivity sweep
# ---------------------------------------------------------------------------

SensitivityKey = tuple[float, str]


def run_p_los_sensitivity(
    seed: int = config.DEFAULT_SEED,
    n_steps: int = config.DEFAULT_STEPS,
    persistence_k: int = config.SENSITIVITY_PERSISTENCE_K,
    environment: str = config.ENV_URBAN,
    mode: str = config.MODE_IDM,
    multipliers: Sequence[float] = config.SENSITIVITY_DECAY_MULTIPLIERS,
    density_levels: Sequence[str] = config.ORDERED_DENSITIES,
) -> dict[SensitivityKey, dict[str, float]]:
    """Run the p_los decay sensitivity sweep via ``iter_simulation_steps``.

    For every ``(decay multiplier, density)`` pair, re-runs the full
    deterministic simulation with the environment LOS decay length scaled by
    the multiplier. Config defaults are untouched.

    Parameters
    ----------
    seed : int, optional
        RNG seed shared by every run.
    n_steps : int, optional
        Steps per run (each ``config.DT_S`` seconds).
    persistence_k : int, optional
        Receiver NLOS persistence ``k`` (reported model uses 5).
    environment : str, optional
        Propagation environment.
    mode : str, optional
        Mobility mode.
    multipliers : Sequence[float], optional
        Dimensionless decay multipliers.
    density_levels : Sequence[str], optional
        Density levels to run.

    Returns
    -------
    dict[tuple[float, str], dict[str, float]]
        Maps ``(multiplier, density)`` to ``mean_degree`` (links/vehicle),
        ``closed_mean_duration_s`` (s), and ``total_breaks`` (count).
    """
    results: dict[SensitivityKey, dict[str, float]] = {}
    for multiplier in multipliers:
        for density_level in density_levels:
            degree_sum = 0.0
            breaks_total = 0
            closed_mean_s = 0.0
            for snap in iter_simulation_steps(
                seed=seed,
                density_level=density_level,
                environment=environment,
                n_steps=n_steps,
                out_dir=None,
                mode=mode,
                link_nlos_persistence_k=persistence_k,
                los_decay_multiplier=float(multiplier),
            ):
                degree_sum += float(snap.update_result["mean_degree"])
                breaks_total += int(snap.update_result["link_breaks"])
                closed_mean_s = float(snap.update_result["mean_link_duration_s"])
            results[(float(multiplier), density_level)] = {
                "mean_degree": degree_sum / float(n_steps),
                "closed_mean_duration_s": closed_mean_s,
                "total_breaks": float(breaks_total),
            }
    return results


def plot_p_los_sensitivity(
    out_dir: str | Path,
    results: dict[SensitivityKey, dict[str, float]] | None = None,
    seed: int = config.DEFAULT_SEED,
    n_steps: int = config.DEFAULT_STEPS,
    persistence_k: int = config.SENSITIVITY_PERSISTENCE_K,
    environment: str = config.ENV_URBAN,
    mode: str = config.MODE_IDM,
    multipliers: Sequence[float] = config.SENSITIVITY_DECAY_MULTIPLIERS,
    density_levels: Sequence[str] = config.ORDERED_DENSITIES,
) -> tuple[Path, Path]:
    """Write ``p_los_sensitivity.png`` (mean degree) and ``p_los_sensitivity_duration.png``.

    Parameters
    ----------
    out_dir : str or Path
        Output directory root.
    results : dict or None, optional
        Precomputed output of ``run_p_los_sensitivity``; computed if ``None``.
    seed : int, optional
        RNG seed (used for the sweep and the subtitle).
    n_steps : int, optional
        Steps per run.
    persistence_k : int, optional
        Receiver NLOS persistence ``k``.
    environment : str, optional
        Propagation environment.
    mode : str, optional
        Mobility mode.
    multipliers : Sequence[float], optional
        Dimensionless decay multipliers (one line each).
    density_levels : Sequence[str], optional
        Ordered density labels on the x-axis.

    Returns
    -------
    tuple[Path, Path]
        Paths of the degree figure and the duration figure inside ``out_dir``.
    """
    if results is None:
        results = run_p_los_sensitivity(
            seed=seed,
            n_steps=n_steps,
            persistence_k=persistence_k,
            environment=environment,
            mode=mode,
            multipliers=multipliers,
            density_levels=density_levels,
        )

    x_positions = np.arange(len(density_levels))
    mode_label = "IDM" if mode == config.MODE_IDM else f"fixed-speed ({mode})"
    subtitle = f"k={persistence_k}, {environment}, seed={seed}, {n_steps} steps {mode_label}"
    written: list[Path] = []

    panels = (
        (
            "mean_degree",
            "mean node degree (links/vehicle)",
            "Result robust to p_los decay rate: breaks and degree ordering\npreserved across decay multipliers.",
            config.P_LOS_SENSITIVITY_PLOT_FILENAME,
            "{:.2f}",
        ),
        (
            "closed_mean_duration_s",
            "mean closed-link duration (s)",
            f"Closed-link duration vs density across p_los decay multipliers (k={persistence_k})",
            config.P_LOS_SENSITIVITY_DURATION_PLOT_FILENAME,
            "{:.2f}",
        ),
    )
    for metric_key, y_label, title, filename, value_fmt in panels:
        fig = Figure(figsize=(config.PLOT_FIG_WIDTH, config.PLOT_FIG_HEIGHT))
        ax = fig.subplots()
        for idx, multiplier in enumerate(multipliers):
            color = config.SENSITIVITY_MULTIPLIER_COLORS[
                idx % len(config.SENSITIVITY_MULTIPLIER_COLORS)
            ]
            y_vals = [results[(float(multiplier), lvl)][metric_key] for lvl in density_levels]
            value_text = " / ".join(value_fmt.format(y_val) for y_val in y_vals)
            ax.plot(
                x_positions,
                y_vals,
                color=color,
                marker="o",
                label=f"{multiplier:g}x:  {value_text}",
            )
        ax.set_xticks(x_positions, labels=list(density_levels))
        ax.set_xlabel("vehicle density level")
        ax.set_ylabel(y_label)
        ax.set_title(title, fontsize=config.SENSITIVITY_TITLE_WRAP_FONTSIZE)
        ax.margins(y=0.15)
        ax.legend(
            title=f"LOS decay multiplier: values at {' / '.join(density_levels)}",
            loc=config.SENSITIVITY_LEGEND_LOC,
            fontsize=config.SUBTITLE_FONTSIZE + 1.0,
        )
        _add_run_subtitle(fig, subtitle)
        fig.tight_layout(rect=config.SINGLE_PANEL_LAYOUT_RECT)
        target_path = _resolve_contained_path(out_dir, filename)
        fig.savefig(target_path, dpi=config.PLOT_DPI)
        logger.info("Wrote %s", target_path)
        written.append(target_path)

    return written[0], written[1]


# ---------------------------------------------------------------------------
# Plot 9 — multi-seed robustness study (10 seeds x 2 k x 3 densities)
# ---------------------------------------------------------------------------


def run_multi_seed_study(
    out_dir: str | Path,
    seeds: Sequence[int] = config.MULTI_SEED_SEEDS,
    k_values: Sequence[int] = config.MULTI_SEED_K_VALUES,
    density_levels: Sequence[str] = config.ORDERED_DENSITIES,
    environment: str = config.ENV_URBAN,
    mode: str = config.MODE_IDM,
    n_steps: int = config.DEFAULT_STEPS,
) -> tuple[pd.DataFrame, pd.DataFrame, list[tuple[int, str, int, str]]]:
    """Run the multi-seed robustness sweep via ``iter_simulation_steps``.

    Writes per-run CSVs strictly under ``out_dir/multi_seed/k<k>/seed_<seed>/``
    (leaving frozen baseline CSVs untouched) and writes the aggregate summary
    to ``out_dir/multi_seed_results.csv`` with columns
    ``k, density, metric, mean, std, min, max, n_seeds``.

    Any run that violates the steady-state count-lock invariant (``+/-1`` of
    target vehicle count across the final half of the run) is skipped and
    reported rather than included.

    Parameters
    ----------
    out_dir : str or Path
        Output directory root.
    seeds : Sequence[int], optional
        Deterministic RNG seeds (defaults to 10 seeds starting with 42).
    k_values : Sequence[int], optional
        Receiver NLOS persistence values ``k`` (defaults to ``(1, 5)``).
    density_levels : Sequence[str], optional
        Ordered density levels (defaults to ``("low", "medium", "high")``).
    environment : str, optional
        Propagation environment (defaults to ``"urban"``).
    mode : str, optional
        Mobility mode (defaults to ``"idm"``).
    n_steps : int, optional
        Simulation steps per run (each ``config.DT_S`` seconds, defaults to 600).

    Returns
    -------
    tuple[pandas.DataFrame, pandas.DataFrame, list[tuple[int, str, int, str]]]
        ``(summary_df, per_run_df, skipped_runs)`` where ``duration_closed``
        and ``duration_all`` are in seconds (s), ``degree`` is in
        links/vehicle, and ``breaks`` is a count.
    """
    per_run_records: list[dict[str, int | float | str]] = []
    skipped_runs: list[tuple[int, str, int, str]] = []
    steady_start_step = n_steps // 2

    for k_val in k_values:
        for density_level in density_levels:
            target_n = config.DENSITY_VEHICLE_COUNTS[density_level]
            for seed in seeds:
                run_root = _resolve_contained_path(
                    out_dir=out_dir,
                    filename=Path(config.MULTI_SEED_SUBDIR)
                    / f"k{int(k_val)}"
                    / f"seed_{int(seed)}",
                )
                count_lock_ok = True
                max_drift = 0
                for snap in iter_simulation_steps(
                    seed=int(seed),
                    density_level=density_level,
                    environment=environment,
                    n_steps=n_steps,
                    out_dir=run_root,
                    mode=mode,
                    link_nlos_persistence_k=int(k_val),
                ):
                    if snap.step > steady_start_step:
                        drift = abs(int(snap.update_result["n_vehicles"]) - target_n)
                        if drift > max_drift:
                            max_drift = drift
                        if drift > 1:
                            count_lock_ok = False

                if not count_lock_ok:
                    reason = (
                        f"count-lock drift={max_drift} (>1) for target={target_n}"
                    )
                    logger.warning(
                        "Skipping (k=%d, density=%s, seed=%d): %s",
                        k_val,
                        density_level,
                        seed,
                        reason,
                    )
                    skipped_runs.append((int(k_val), density_level, int(seed), reason))
                    continue

                metrics_df = load_metrics(run_root, density_level)
                links_df = load_links(run_root, density_level)
                per_run_records.append(
                    {
                        "k": int(k_val),
                        "density": density_level,
                        "seed": int(seed),
                        "breaks": float(metrics_df["link_breaks"].sum()),
                        "degree": float(metrics_df["mean_degree"].mean()),
                        "degree_final_step": float(metrics_df["mean_degree"].iloc[-1]),
                        "duration_closed": float(
                            metrics_df["mean_link_duration_s"].iloc[-1]
                        ),
                        "duration_all": (
                            float(links_df["duration_s"].mean())
                            if not links_df.empty
                            else 0.0
                        ),
                    }
                )

    per_run_df = pd.DataFrame(per_run_records)
    summary_rows: list[dict[str, int | float | str]] = []
    metric_names = ("breaks", "degree", "duration_closed", "duration_all")

    for k_val in k_values:
        for density_level in density_levels:
            sub = per_run_df[
                (per_run_df["k"] == int(k_val))
                & (per_run_df["density"] == density_level)
            ]
            n_ok = int(len(sub))
            for metric_name in metric_names:
                vals = sub[metric_name].to_numpy(dtype=float)
                mean_val = float(np.mean(vals)) if n_ok > 0 else 0.0
                std_val = float(np.std(vals, ddof=1)) if n_ok > 1 else 0.0
                min_val = float(np.min(vals)) if n_ok > 0 else 0.0
                max_val = float(np.max(vals)) if n_ok > 0 else 0.0
                summary_rows.append(
                    {
                        "k": int(k_val),
                        "density": density_level,
                        "metric": metric_name,
                        "mean": mean_val,
                        "std": std_val,
                        "min": min_val,
                        "max": max_val,
                        "n_seeds": n_ok,
                    }
                )

    summary_df = pd.DataFrame(summary_rows, columns=list(config.MULTI_SEED_RESULTS_COLUMNS))
    summary_csv_path = _resolve_contained_path(
        out_dir=out_dir, filename=config.MULTI_SEED_RESULTS_CSV_FILENAME
    )
    summary_csv_path.parent.mkdir(parents=True, exist_ok=True)
    summary_df.to_csv(summary_csv_path, index=False)
    logger.info("Wrote %s (%d rows)", summary_csv_path, len(summary_df))
    return summary_df, per_run_df, skipped_runs


def plot_multi_seed_results(
    out_dir: str | Path,
    summary_df: pd.DataFrame | None = None,
    k_values: Sequence[int] = config.MULTI_SEED_K_VALUES,
    density_levels: Sequence[str] = config.ORDERED_DENSITIES,
    environment: str = config.ENV_URBAN,
    mode: str = config.MODE_IDM,
    n_steps: int = config.DEFAULT_STEPS,
) -> tuple[Path, Path, Path]:
    """Write ``multi_seed_breaks.png``, ``multi_seed_degree.png``, and ``multi_seed_duration.png``.

    Each figure plots grouped bars (``k=1`` vs ``k=5``) across density levels
    with ``+/- 1 std`` error bars and ``mean +/- std`` annotations.

    Parameters
    ----------
    out_dir : str or Path
        Output directory root containing ``multi_seed_results.csv``.
    summary_df : pandas.DataFrame or None, optional
        Precomputed summary DataFrame; loaded from ``out_dir/multi_seed_results.csv``
        when ``None``.
    k_values : Sequence[int], optional
        Persistence levels to plot side by side (defaults to ``(1, 5)``).
    density_levels : Sequence[str], optional
        Ordered density labels on the x-axis.
    environment : str, optional
        Propagation environment shown in subtitle.
    mode : str, optional
        Mobility mode shown in subtitle.
    n_steps : int, optional
        Steps per run shown in subtitle.

    Returns
    -------
    tuple[Path, Path, Path]
        Paths of ``(breaks_png, degree_png, duration_png)`` inside ``out_dir``.
    """
    if summary_df is None:
        csv_path = _resolve_contained_path(
            out_dir=out_dir, filename=config.MULTI_SEED_RESULTS_CSV_FILENAME
        )
        if not csv_path.is_file():
            raise FileNotFoundError(f"Missing multi-seed summary CSV: {csv_path}")
        summary_df = pd.read_csv(csv_path)

    x_positions = np.arange(len(density_levels), dtype=float)
    bar_width = config.MULTI_SEED_BAR_WIDTH
    n_k = len(k_values)
    offsets = (np.arange(n_k, dtype=float) - 0.5 * (n_k - 1)) * bar_width
    n_by_level = {
        lvl: int(summary_df[summary_df["density"] == lvl]["n_seeds"].min())
        for lvl in density_levels
    }
    x_tick_labels = [f"{lvl} (n={n_by_level[lvl]})" for lvl in density_levels]
    if (
        n_by_level.get("low") == 10
        and n_by_level.get("medium") == 10
        and n_by_level.get("high") == 9
    ):
        seeds_note = "low/medium: n=10 seeds; high: n=9 (seed=161 excluded for count-lock drift)"
    else:
        seeds_note = "; ".join(f"{lvl}: n={n_by_level[lvl]} seeds" for lvl in density_levels)
    mode_label = "IDM" if mode == config.MODE_IDM else f"fixed-speed ({mode})"
    subtitle = (
        f"{n_steps}-step {mode_label}, {environment}, "
        f"k in {{{','.join(str(k) for k in k_values)}}}, error bars = +/-1 std\n"
        f"{seeds_note}"
    )

    specs = (
        (
            "breaks",
            "total link breaks (count)",
            "Total link breaks across 10 seeds (k=1 vs k=5)",
            config.MULTI_SEED_BREAKS_PLOT_FILENAME,
            lambda m, s: f"{m:,.0f}\n+/-{s:,.0f}",
        ),
        (
            "degree",
            "mean node degree (links/vehicle)",
            "Mean node degree across 10 seeds (k=1 vs k=5)",
            config.MULTI_SEED_DEGREE_PLOT_FILENAME,
            lambda m, s: f"{m:.2f}\n+/-{s:.2f}",
        ),
        (
            "duration_closed",
            "mean closed-link duration (s)",
            "Mean closed-link duration across 10 seeds (k=1 vs k=5)",
            config.MULTI_SEED_DURATION_PLOT_FILENAME,
            lambda m, s: f"{m:.2f}\n+/-{s:.2f}",
        ),
    )

    written_paths: list[Path] = []
    for metric_key, y_label, title, filename, fmt_fn in specs:
        fig = Figure(figsize=(config.PLOT_FIG_WIDTH, config.PLOT_FIG_HEIGHT))
        ax = fig.subplots()
        max_bar_top = 0.0

        for idx_k, k_val in enumerate(k_values):
            means: list[float] = []
            stds: list[float] = []
            for lvl in density_levels:
                row = summary_df[
                    (summary_df["k"] == int(k_val))
                    & (summary_df["density"] == lvl)
                    & (summary_df["metric"] == metric_key)
                ]
                if row.empty:
                    raise ValueError(
                        f"Missing summary row for (k={k_val}, density={lvl}, metric={metric_key})."
                    )
                means.append(float(row["mean"].iloc[0]))
                stds.append(float(row["std"].iloc[0]))

            color = config.MULTI_SEED_K_COLORS.get(int(k_val), "tab:gray")
            bars = ax.bar(
                x_positions + offsets[idx_k],
                means,
                width=bar_width,
                yerr=stds,
                capsize=4,
                color=color,
                label=f"k={k_val}",
            )
            for bar, mean_val, std_val in zip(bars, means, stds):
                top_y = mean_val + std_val
                if top_y > max_bar_top:
                    max_bar_top = top_y
                ax.annotate(
                    fmt_fn(mean_val, std_val),
                    xy=(bar.get_x() + 0.5 * bar.get_width(), top_y),
                    xytext=(0, 4),
                    textcoords="offset points",
                    ha="center",
                    va="bottom",
                    fontsize=config.SUBTITLE_FONTSIZE,
                )

        ax.set_xticks(x_positions, labels=x_tick_labels)
        ax.set_xlabel("vehicle density level")
        ax.set_ylabel(y_label)
        ax.set_title(title)
        ax.set_ylim(0.0, max_bar_top * 1.24 if max_bar_top > 0.0 else 1.0)
        ax.legend(loc="upper left")
        _add_run_subtitle(fig, subtitle)
        fig.tight_layout(rect=(0.0, 0.08, 1.0, 1.0))

        target_path = _resolve_contained_path(out_dir=out_dir, filename=filename)
        fig.savefig(target_path, dpi=config.PLOT_DPI)
        logger.info("Wrote %s", target_path)
        written_paths.append(target_path)

    return written_paths[0], written_paths[1], written_paths[2]
