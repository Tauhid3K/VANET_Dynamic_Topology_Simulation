"""Integration tests for the vanet_sim.__main__ CLI contract."""

from __future__ import annotations

from pathlib import Path

import pytest

from vanet_sim.__main__ import main


def test_single_density_runs_and_writes_per_density_figures(tmp_path: Path) -> None:
    """Single-density CLI run must write its CSVs + per-density figures and skip cross-density plots."""
    out_dir = tmp_path / "single_high"
    exit_code = main(["--density", "high", "--steps", "50", "--out-dir", str(out_dir)])
    assert exit_code == 0

    assert (out_dir / "high" / "metrics.csv").is_file()
    assert (out_dir / "high" / "links.csv").is_file()
    assert (out_dir / "mean_degree_timeseries.png").is_file()
    assert (out_dir / "topology.gif").is_file()

    assert not (out_dir / "break_rate_vs_density.png").exists()
    assert not (out_dir / "duration_histogram_low_vs_high.png").exists()
    assert not (out_dir / "environment_comparison.png").exists()


def test_all_densities_writes_all_figures(tmp_path: Path) -> None:
    """--density all --environment all must write all density CSVs and all five visual artifacts."""
    out_dir = tmp_path / "full_matrix"
    exit_code = main(
        [
            "--density",
            "all",
            "--environment",
            "all",
            "--steps",
            "50",
            "--out-dir",
            str(out_dir),
        ]
    )
    assert exit_code == 0

    for density in ("low", "medium", "high"):
        assert (out_dir / density / "metrics.csv").is_file()
        assert (out_dir / density / "links.csv").is_file()
        assert (out_dir / "highway" / density / "metrics.csv").is_file()
        assert (out_dir / "highway" / density / "links.csv").is_file()

    for artifact_name in (
        "break_rate_vs_density.png",
        "duration_histogram_low_vs_high.png",
        "mean_degree_timeseries.png",
        "environment_comparison.png",
        "topology.gif",
    ):
        artifact_path = out_dir / artifact_name
        assert artifact_path.is_file(), f"Missing {artifact_name}"
        assert artifact_path.stat().st_size > 0


def test_visualize_only_uses_existing_csvs(tmp_path: Path) -> None:
    """--visualize-only must re-render from saved CSVs without touching metrics.csv mtime, and exit 1 if missing."""
    out_dir = tmp_path / "viz_only"
    assert (
        main(["--density", "high", "--steps", "50", "--out-dir", str(out_dir)]) == 0
    )

    metrics_path = out_dir / "high" / "metrics.csv"
    mtime_before_ns = metrics_path.stat().st_mtime_ns

    exit_code = main(
        ["--visualize-only", "--density", "high", "--out-dir", str(out_dir)]
    )
    assert exit_code == 0
    assert metrics_path.stat().st_mtime_ns == mtime_before_ns

    # Missing CSV directory must fail with exit code 1
    missing_dir = tmp_path / "empty_dir"
    assert (
        main(["--visualize-only", "--density", "high", "--out-dir", str(missing_dir)])
        == 1
    )


def test_bad_args_exit_code_2() -> None:
    """Invalid CLI flags or choices must return exit code 2."""
    assert main(["--density", "bogus"]) == 2


def test_default_invocation_reproduces_everything(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Default invocation (no flags except --steps 50) must exit 0 and populate ./output/."""
    monkeypatch.chdir(tmp_path)
    exit_code = main(["--steps", "50"])
    assert exit_code == 0

    default_out = tmp_path / "output"
    for density in ("low", "medium", "high"):
        assert (default_out / density / "metrics.csv").is_file()
        assert (default_out / density / "links.csv").is_file()

    for artifact_name in (
        "break_rate_vs_density.png",
        "duration_histogram_low_vs_high.png",
        "mean_degree_timeseries.png",
        "topology.gif",
    ):
        assert (default_out / artifact_name).is_file()
        assert (default_out / artifact_name).stat().st_size > 0
