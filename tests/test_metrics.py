"""Unit tests for metrics.py CSV schema, cumulative closed durations, and pandas round-trip."""

from __future__ import annotations

import csv
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from vanet_sim import config
from vanet_sim.metrics import MetricsWriter, write_metrics_header, write_metrics_row
from vanet_sim.mobility import Road
from vanet_sim.topology import TopologyManager
from vanet_sim.vehicle import Vehicle

EXPECTED_HARDCODED_COLUMNS: list[str] = [
    "step",
    "time_s",
    "density_level",
    "active_links",
    "mean_degree",
    "link_breaks",
    "mean_link_duration_s",
    "n_vehicles",
]


def test_header_matches_exact_eight_columns_in_order(tmp_path: Path) -> None:
    """Header written once must match the exact 8 contract columns in order."""
    csv_path = tmp_path / "metrics.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        write_metrics_header(writer)
        write_metrics_row(
            csv_writer=writer,
            step=1,
            time_s=0.25,
            density_level="low",
            update_result={
                "active_links": 3,
                "mean_degree": 0.5,
                "link_breaks": 0,
                "mean_link_duration_s": 0.0,
                "n_vehicles": 12,
            },
        )

    with csv_path.open("r", encoding="utf-8") as handle:
        rows = list(csv.reader(handle))

    assert rows[0] == EXPECTED_HARDCODED_COLUMNS
    assert len(rows) == 2


@pytest.mark.parametrize("density_level", ["low", "medium", "high"])
def test_one_row_per_step_monotone_time_and_density_column(
    tmp_path: Path,
    density_level: str,
) -> None:
    """metrics.csv must have 1 row/step, monotone step, time_s = step*DT_S, and exact density_level."""
    out_dir = tmp_path / density_level
    n_steps = 25
    rng = np.random.default_rng(42)
    road = Road(rng=rng, density_level=density_level, mode="idm")
    tm = TopologyManager(rng=rng, environment="urban", road=road)

    with MetricsWriter(out_dir=out_dir) as metrics_writer:
        for step in range(1, n_steps + 1):
            road.step()
            update_result = tm.update(step=step)
            time_s = float(step) * config.DT_S
            metrics_writer.record_step(
                step=step,
                time_s=time_s,
                density_level=density_level,
                update_result=update_result,
            )

    df = pd.read_csv(out_dir / "metrics.csv")
    assert list(df.columns) == EXPECTED_HARDCODED_COLUMNS
    assert len(df) == n_steps

    steps_arr = df["step"].to_numpy()
    assert np.array_equal(steps_arr, np.arange(1, n_steps + 1))
    assert np.all(np.diff(steps_arr) > 0)
    assert np.allclose(df["time_s"].to_numpy(), steps_arr * config.DT_S)
    assert (df["density_level"] == density_level).all()


def test_mean_link_duration_zero_before_first_close_and_excludes_end_flush(
    tmp_path: Path,
) -> None:
    """mean_link_duration_s must be 0.0 before first close, track closed cumulative mean, and ignore end flush."""
    veh_a = Vehicle(veh_id=0, lane_index=0, x_m=100.0, y_m=0.0, speed_mps=0.0, desired_speed_mps=0.0)
    veh_b = Vehicle(veh_id=1, lane_index=0, x_m=150.0, y_m=0.0, speed_mps=0.0, desired_speed_mps=0.0)
    vehicles = [veh_a, veh_b]

    tm = TopologyManager(
        rng=np.random.default_rng(42),
        environment="urban",
        links_csv_path=tmp_path / "links.csv",
    )

    expected_step_means_s: list[float] = []
    with MetricsWriter(out_dir=tmp_path) as metrics_writer:
        # Steps 1..4: pair (0, 1) stays UP (50 m apart) -> 0 closed links -> mean = 0.0 s
        for step in range(1, 5):
            res = tm.update(step=step, vehicles=vehicles)
            assert res["mean_link_duration_s"] == 0.0
            expected_step_means_s.append(float(res["mean_link_duration_s"]))
            metrics_writer.record_step(
                step=step,
                time_s=float(step) * config.DT_S,
                density_level="low",
                update_result=res,
            )

        # Step 5: move veh_b out to 1400 m (1300 m gap) -> link closes with duration 4 * DT_S = 1.0 s
        veh_b.x_m = 1400.0
        res_break = tm.update(step=5, vehicles=vehicles)
        assert res_break["link_breaks"] == 1
        assert res_break["mean_link_duration_s"] == pytest.approx(4.0 * config.DT_S)
        expected_step_means_s.append(float(res_break["mean_link_duration_s"]))
        metrics_writer.record_step(
            step=5,
            time_s=5.0 * config.DT_S,
            density_level="low",
            update_result=res_break,
        )

        # Steps 6..8: bring veh_b back to 150 m -> new active link open through final_step=8
        veh_b.x_m = 150.0
        for step in range(6, 9):
            res_reopen = tm.update(step=step, vehicles=vehicles)
            assert res_reopen["mean_link_duration_s"] == pytest.approx(4.0 * config.DT_S)
            expected_step_means_s.append(float(res_reopen["mean_link_duration_s"]))
            metrics_writer.record_step(
                step=step,
                time_s=float(step) * config.DT_S,
                density_level="low",
                update_result=res_reopen,
            )

    # Flush right-censored link at end of run (duration (8 - 6) * DT_S = 0.5 s -> links.csv only)
    flushed = tm.flush(final_step=8)
    assert len(flushed) == 1

    df = pd.read_csv(tmp_path / "metrics.csv")
    assert list(df["mean_link_duration_s"].iloc[:4]) == [0.0, 0.0, 0.0, 0.0]
    assert np.allclose(df["mean_link_duration_s"].to_numpy(), expected_step_means_s)
    # Final per-step row reflects closed-only cumulative mean (1.0 s), not right-censored flush
    assert float(df["mean_link_duration_s"].iloc[-1]) == pytest.approx(4.0 * config.DT_S)


def test_pandas_round_trip_column_order_and_dtypes(tmp_path: Path) -> None:
    """Round-trip metrics.csv through pandas and verify exact column order, dtypes, and out_dir containment."""
    rng = np.random.default_rng(7)
    road = Road(rng=rng, density_level="medium", mode="idm")
    tm = TopologyManager(rng=rng, environment="urban", road=road)

    with MetricsWriter(out_dir=tmp_path) as metrics_writer:
        for step in range(1, 16):
            road.step()
            res = tm.update(step=step)
            metrics_writer.record_step(
                step=step,
                time_s=float(step) * config.DT_S,
                density_level="medium",
                update_result=res,
            )

    df = pd.read_csv(tmp_path / "metrics.csv")
    assert list(df.columns) == EXPECTED_HARDCODED_COLUMNS

    for int_col in ("step", "active_links", "link_breaks", "n_vehicles"):
        assert pd.api.types.is_integer_dtype(df[int_col]), (
            f"Expected integer dtype for {int_col}, got {df[int_col].dtype}"
        )
    for float_col in ("time_s", "mean_degree", "mean_link_duration_s"):
        assert pd.api.types.is_float_dtype(df[float_col]), (
            f"Expected float dtype for {float_col}, got {df[float_col].dtype}"
        )
    assert pd.api.types.is_string_dtype(df["density_level"])

    # Verify I/O outside configured out_dir is rejected
    with pytest.raises(ValueError):
        MetricsWriter(out_dir=tmp_path, filename="../escaped_metrics.csv")
