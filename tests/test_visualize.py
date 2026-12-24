"""Minimal smoke tests for visualize.py (file outputs, write confinement, RNG isolation)."""

from __future__ import annotations

import builtins
import io
from pathlib import Path
import random

import numpy as np
import pytest

from vanet_sim import config, sim, visualize

SEED = 42
# 60 s animation needs 240 steps at DT_S = 0.25 s; 250 leaves margin for closed links.
N_STEPS = 250

EXPECTED_FILENAMES: tuple[str, ...] = (
    "break_rate_vs_density.png",
    "duration_histogram_low_vs_high.png",
    "mean_degree_timeseries.png",
    "topology.gif",
)


def _write_run_artifacts(
    out_dir: Path,
    density_level: str,
    environment: str = "urban",
    persistence_k: int = 1,
) -> None:
    """Write metrics.csv and links.csv using sim.iter_simulation_steps."""
    if persistence_k != 1:
        target_root = out_dir / f"k{persistence_k}"
    elif environment == "urban":
        target_root = out_dir
    else:
        target_root = out_dir / environment

    for _ in sim.iter_simulation_steps(
        seed=SEED,
        density_level=density_level,
        environment=environment,
        n_steps=N_STEPS,
        out_dir=target_root,
        mode="idm",
        link_nlos_persistence_k=persistence_k,
    ):
        pass


@pytest.fixture(scope="module")
def artifact_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Module-scoped out_dir holding saved CSV artifacts for urban, highway, and k=5 high."""
    out_dir = tmp_path_factory.mktemp("vanet_out")
    for env in ("urban", "highway"):
        for density_level in config.ORDERED_DENSITIES:
            _write_run_artifacts(out_dir, density_level, environment=env)
    _write_run_artifacts(out_dir, "high", environment="urban", persistence_k=5)
    return out_dir


def _render_all(out_dir: Path) -> list[Path]:
    """Run all four plot functions against ``out_dir``."""
    return visualize.render_all_figures(out_dir, seed=SEED, mode="idm", environment="urban")


def test_all_figures_written(artifact_dir: Path) -> None:
    """All four artifacts must exist in out_dir with size > 0 bytes."""
    written_paths = _render_all(artifact_dir)
    assert [path.name for path in written_paths] == list(EXPECTED_FILENAMES)
    for filename in EXPECTED_FILENAMES:
        artifact_path = artifact_dir / filename
        assert artifact_path.is_file(), f"Missing artifact {artifact_path}"
        size_bytes = artifact_path.stat().st_size
        assert size_bytes > 0
        print(f"{filename}: {size_bytes} bytes")


def test_environment_comparison_written(artifact_dir: Path) -> None:
    """environment_comparison.png must be written to out_dir with size > 0 bytes."""
    written_path = visualize.plot_environment_comparison(
        artifact_dir, mode="idm", seed=SEED
    )
    assert written_path.name == "environment_comparison.png"
    assert written_path.is_file()
    size_bytes = written_path.stat().st_size
    assert size_bytes > 0
    print(f"{written_path.name}: {size_bytes} bytes")


def test_duration_vs_k_written(artifact_dir: Path) -> None:
    """duration_vs_k.png must be written to out_dir with size > 0 bytes."""
    written_path = visualize.plot_duration_vs_k(
        artifact_dir, n_steps=N_STEPS, seed=SEED
    )
    assert written_path.name == "duration_vs_k.png"
    assert written_path.is_file()
    size_bytes = written_path.stat().st_size
    assert size_bytes > 0
    print(f"{written_path.name}: {size_bytes} bytes")


def test_k_comparison_gif_written(artifact_dir: Path) -> None:
    """topology_k_comparison.gif must be written to out_dir with size > 0 bytes."""
    written_path = visualize.animate_topology_k_comparison(artifact_dir, seed=SEED)
    assert written_path.name == "topology_k_comparison.gif"
    assert written_path.is_file()
    size_bytes = written_path.stat().st_size
    assert size_bytes > 0
    print(f"{written_path.name}: {size_bytes} bytes")


def test_k_comparison_cross_check_fires(tmp_path: Path) -> None:
    """Corrupting active_links in a panel's saved metrics.csv must trigger RuntimeError."""
    import pandas as pd

    short_steps = 15
    for density_level, k_val in (("low", 1), ("high", 1), ("high", 5)):
        root = tmp_path if k_val == 1 else tmp_path / f"k{k_val}"
        for _ in sim.iter_simulation_steps(
            seed=SEED,
            density_level=density_level,
            environment="urban",
            n_steps=short_steps,
            out_dir=root,
            mode="idm",
            link_nlos_persistence_k=k_val,
        ):
            pass

    # Corrupt active_links on step 5 of the high k=5 panel's metrics.csv
    corrupted_csv = tmp_path / "k5" / "high" / "metrics.csv"
    df = pd.read_csv(corrupted_csv)
    df.loc[df["step"] == 5, "active_links"] = int(df.loc[df["step"] == 5, "active_links"].iloc[0]) + 7
    df.to_csv(corrupted_csv, index=False)

    with pytest.raises(RuntimeError, match="Replay mismatch"):
        visualize.animate_topology_k_comparison(
            tmp_path,
            seed=SEED,
            duration_s=short_steps * config.DT_S,
        )


def test_no_out_of_out_dir_writes(artifact_dir: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Any write-mode open() outside out_dir during visualization must raise (and none occur)."""
    resolved_out_dir = artifact_dir.resolve()
    real_open = builtins.open
    write_mode_chars = set("wax+")

    def guarded_open(file: object, mode: str = "r", *args: object, **kwargs: object):  # type: ignore[no-untyped-def]
        if isinstance(file, (str, Path)) and write_mode_chars & set(mode):
            target = Path(file).resolve()
            if target != resolved_out_dir and resolved_out_dir not in target.parents:
                raise PermissionError(f"Write outside out_dir attempted: {target}")
        return real_open(file, mode, *args, **kwargs)

    monkeypatch.setattr(builtins, "open", guarded_open)
    monkeypatch.setattr(io, "open", guarded_open)

    _render_all(artifact_dir)

    # Sanity: the guard itself rejects an outside write.
    with pytest.raises(PermissionError):
        guarded_open(resolved_out_dir.parent / "escaped.txt", "w")


def test_no_global_rng(artifact_dir: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Visualization (including the animation replay) must not call global RNGs."""

    def _forbidden_rng(*_args: object, **_kwargs: object) -> None:
        raise RuntimeError("Forbidden global RNG call detected!")

    for attr in ("random", "uniform", "normal", "randint", "rand", "randn", "choice"):
        monkeypatch.setattr(np.random, attr, _forbidden_rng)
    monkeypatch.setattr(random, "random", _forbidden_rng)
    monkeypatch.setattr(random, "uniform", _forbidden_rng)

    _render_all(artifact_dir)


@pytest.fixture(scope="module")
def sensitivity_results() -> dict:
    """Run the full p_los decay sweep once (k=5, urban, seed 42, 600-step IDM)."""
    return visualize.run_p_los_sensitivity(seed=SEED)


def test_p_los_sensitivity_written(tmp_path: Path, sensitivity_results: dict) -> None:
    """Both sensitivity figures are written; breaks/degree strictly monotone at every multiplier.

    Asserted (robust): breaks and degree strictly monotone at every multiplier,
    and low density has the shortest closed duration at every multiplier (gaps
    of 0.6-1.3 s). The medium-vs-high duration order is printed, not asserted,
    because its gap is small and seed-sensitive.
    """
    degree_path, duration_path = visualize.plot_p_los_sensitivity(
        tmp_path, results=sensitivity_results, seed=SEED
    )
    for path in (degree_path, duration_path):
        assert path.is_file()
        assert path.stat().st_size > 0
        print(f"{path.name}: {path.stat().st_size} bytes")

    levels = config.ORDERED_DENSITIES
    for multiplier in config.SENSITIVITY_DECAY_MULTIPLIERS:
        degrees = [sensitivity_results[(multiplier, lvl)]["mean_degree"] for lvl in levels]
        breaks = [sensitivity_results[(multiplier, lvl)]["total_breaks"] for lvl in levels]
        durations = {
            lvl: sensitivity_results[(multiplier, lvl)]["closed_mean_duration_s"] for lvl in levels
        }
        assert degrees[0] < degrees[1] < degrees[2], f"degree not monotone at {multiplier}x"
        assert breaks[0] < breaks[1] < breaks[2], f"breaks not monotone at {multiplier}x"
        assert durations["low"] < durations["medium"], f"low not shortest at {multiplier}x"
        assert durations["low"] < durations["high"], f"low not shortest at {multiplier}x"
        # Printed only, not asserted: the medium-vs-high gap is 0.08 s at 1.5x and
        # 0.10 s at 2.0x. These gaps are seed-sensitive, so a different seed or numpy
        # version may flip them without any model change. Observed values: RESULTS.md.
        order = " > ".join(sorted(levels, key=lambda lvl: -durations[lvl]))
        print(f"{multiplier:g}x duration ordering: {order}")


@pytest.mark.slow
def test_multi_seed_breaks_and_degree_monotone_robust(tmp_path: Path) -> None:
    """Across all 10 seeds and k in {1, 5}, breaks and degree must be strictly monotone in density."""
    summary_df, per_run_df, skipped = visualize.run_multi_seed_study(
        out_dir=tmp_path,
        seeds=config.MULTI_SEED_SEEDS,
        k_values=config.MULTI_SEED_K_VALUES,
        density_levels=config.ORDERED_DENSITIES,
        environment=config.ENV_URBAN,
        mode=config.MODE_IDM,
        n_steps=config.DEFAULT_STEPS,
    )
    assert (tmp_path / config.MULTI_SEED_RESULTS_CSV_FILENAME).is_file()
    assert list(summary_df.columns) == list(config.MULTI_SEED_RESULTS_COLUMNS)

    fig_paths = visualize.plot_multi_seed_results(tmp_path, summary_df=summary_df)
    for fig_path in fig_paths:
        assert fig_path.is_file()
        assert fig_path.stat().st_size > 0

    if skipped:
        print(f"Skipped runs (count-lock): {skipped}")

    for k_val in config.MULTI_SEED_K_VALUES:
        k_sub = per_run_df[per_run_df["k"] == k_val]
        for seed in config.MULTI_SEED_SEEDS:
            seed_sub = k_sub[k_sub["seed"] == seed]
            if len(seed_sub) < len(config.ORDERED_DENSITIES):
                continue
            by_density = seed_sub.set_index("density")
            breaks_vals = [float(by_density.loc[d, "breaks"]) for d in config.ORDERED_DENSITIES]
            degree_vals = [float(by_density.loc[d, "degree"]) for d in config.ORDERED_DENSITIES]
            dur_vals = {d: float(by_density.loc[d, "duration_closed"]) for d in config.ORDERED_DENSITIES}
            assert breaks_vals[0] < breaks_vals[1] < breaks_vals[2], (
                f"breaks not strictly monotone for k={k_val}, seed={seed}: {breaks_vals}"
            )
            assert degree_vals[0] < degree_vals[1] < degree_vals[2], (
                f"degree not strictly monotone for k={k_val}, seed={seed}: {degree_vals}"
            )
            order = " > ".join(sorted(config.ORDERED_DENSITIES, key=lambda d: -dur_vals[d]))
            print(
                f"k={k_val} seed={seed:4d} duration_closed ordering: {order} "
                f"(low={dur_vals['low']:.2f}, med={dur_vals['medium']:.2f}, high={dur_vals['high']:.2f})"
            )
