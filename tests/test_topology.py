"""Unit tests for TopologyManager per-step LOS/NLOS draws and link lifecycle."""

from __future__ import annotations

from pathlib import Path
import random

import numpy as np
import pandas as pd
import pytest

from vanet_sim import config
from vanet_sim.mobility import Road
from vanet_sim.topology import TopologyManager
from vanet_sim.vehicle import Vehicle


def test_los_state_is_redrawn_each_step() -> None:
    """Stationary 300 m pair with nonzero midpoint density must toggle between LOS (up) and NLOS (down)."""
    # Pair (0, 1) sits 300 m apart (midpoint = 250 m, inside 153-690 m LOS-only band).
    # Stationary vehicles 2 and 3 inside [150, 350] m give local_density = 2 / 200 = 0.01 veh/m,
    # so p_los("urban") = exp(-35 * 0.01) ~= 0.705.
    vehicles = [
        Vehicle(veh_id=0, lane_index=0, x_m=100.0, y_m=0.0, speed_mps=0.0, desired_speed_mps=0.0),
        Vehicle(veh_id=1, lane_index=0, x_m=400.0, y_m=0.0, speed_mps=0.0, desired_speed_mps=0.0),
        Vehicle(veh_id=2, lane_index=1, x_m=220.0, y_m=3.5, speed_mps=0.0, desired_speed_mps=0.0),
        Vehicle(veh_id=3, lane_index=1, x_m=280.0, y_m=3.5, speed_mps=0.0, desired_speed_mps=0.0),
    ]
    tm = TopologyManager(rng=np.random.default_rng(42), environment="urban")

    pair_up_outcomes: list[bool] = []
    for step in range(1, 101):
        tm.update(step=step, vehicles=vehicles)
        pair_up_outcomes.append((0, 1) in tm.active_links)

    assert True in pair_up_outcomes, "Expected LOS (link UP) outcomes over 100 steps."
    assert False in pair_up_outcomes, "Expected NLOS (link DOWN) outcomes over 100 steps (no state caching)."


def test_pair_lifecycle_birth_and_death(tmp_path: Path) -> None:
    """A pair up at step k and down at step k+5 must write exact birth, death, duration, and mean_rx_dbm."""
    links_csv_path = tmp_path / "links.csv"
    tm = TopologyManager(
        rng=np.random.default_rng(42),
        environment="urban",
        links_csv_path=links_csv_path,
    )

    veh_a = Vehicle(veh_id=0, lane_index=0, x_m=100.0, y_m=0.0, speed_mps=0.0, desired_speed_mps=0.0)
    veh_b = Vehicle(veh_id=1, lane_index=0, x_m=1400.0, y_m=0.0, speed_mps=0.0, desired_speed_mps=0.0)
    vehicles = [veh_a, veh_b]

    birth_step_k = 10
    # Steps 8 and 9: 1300 m apart -> far beyond 690.5 m LOS horizon, link is down
    for pre_step in (8, 9):
        tm.update(step=pre_step, vehicles=vehicles)
        assert (0, 1) not in tm.active_links

    # Steps k .. k+4 (5 active steps: 10, 11, 12, 13, 14): 50 m apart -> guaranteed up
    veh_b.x_m = 150.0
    recorded_samples_dbm: list[float] = []
    for active_step in range(birth_step_k, birth_step_k + 5):
        tm.update(step=active_step, vehicles=vehicles)
        assert (0, 1) in tm.active_links
        recorded_samples_dbm = list(tm.active_links[(0, 1)].rx_samples_dbm)

    assert len(recorded_samples_dbm) == 5

    # Step k+5 (15): move back out to 1300 m separation -> link breaks
    veh_b.x_m = 1400.0
    step_metrics = tm.update(step=birth_step_k + 5, vehicles=vehicles)
    assert step_metrics["link_breaks"] == 1
    assert (0, 1) not in tm.active_links

    df_links = pd.read_csv(links_csv_path)
    assert tuple(df_links.columns) == config.LINKS_CSV_COLUMNS
    assert len(df_links) == 1

    row = df_links.iloc[0]
    assert int(row["veh_a"]) == 0
    assert int(row["veh_b"]) == 1
    assert int(row["birth_step"]) == birth_step_k
    assert int(row["death_step"]) == birth_step_k + 5
    assert float(row["duration_s"]) == pytest.approx(5.0 * config.DT_S)
    assert float(row["mean_rx_dbm"]) == pytest.approx(
        float(np.mean(recorded_samples_dbm)), rel=1e-12
    )


def test_end_of_run_right_censoring(tmp_path: Path) -> None:
    """Open links at final_step must be flushed to links.csv with death_step=final_step."""
    links_csv_path = tmp_path / "links.csv"
    tm = TopologyManager(
        rng=np.random.default_rng(7),
        environment="urban",
        links_csv_path=links_csv_path,
    )
    vehicles = [
        Vehicle(veh_id=4, lane_index=0, x_m=200.0, y_m=0.0, speed_mps=0.0, desired_speed_mps=0.0),
        Vehicle(veh_id=9, lane_index=0, x_m=240.0, y_m=0.0, speed_mps=0.0, desired_speed_mps=0.0),
    ]

    final_step = 25
    for step in range(1, final_step + 1):
        metrics = tm.update(step=step, vehicles=vehicles)
        assert metrics["active_links"] == 1
        assert metrics["link_breaks"] == 0

    # Prior to flush, no broken links have been written
    df_before = pd.read_csv(links_csv_path)
    assert len(df_before) == 0

    flushed = tm.flush(final_step=final_step)
    assert len(flushed) == 1
    assert len(tm.active_links) == 0

    df_after = pd.read_csv(links_csv_path)
    assert len(df_after) == 1
    row = df_after.iloc[0]
    assert int(row["veh_a"]) == 4
    assert int(row["veh_b"]) == 9
    assert int(row["birth_step"]) == 1
    assert int(row["death_step"]) == final_step
    assert float(row["duration_s"]) == pytest.approx(float(final_step - 1) * config.DT_S)


def test_no_global_rng(monkeypatch: pytest.MonkeyPatch) -> None:
    """TopologyManager and Road must never touch global numpy.random or stdlib random."""

    def _forbidden_rng(*_args: object, **_kwargs: object) -> None:
        raise RuntimeError("Forbidden global RNG call detected!")

    for attr in ("random", "uniform", "normal", "randint", "rand", "randn", "choice"):
        monkeypatch.setattr(np.random, attr, _forbidden_rng)
    monkeypatch.setattr(random, "random", _forbidden_rng)
    monkeypatch.setattr(random, "uniform", _forbidden_rng)

    road = Road(rng=np.random.default_rng(42), density_level="medium", mode="idm")
    tm = TopologyManager(rng=np.random.default_rng(42), environment="urban", road=road)

    for step in range(1, 11):
        road.step()
        step_metrics = tm.update(step=step)
        assert step_metrics["n_vehicles"] == road.n_vehicles


def test_density_affects_link_breaks_at_fixed_speed() -> None:
    """At fixed constant vehicle speed in urban environment, link_breaks must be non-decreasing with density."""
    total_breaks_by_density: dict[str, int] = {}

    for density_level in ("low", "medium", "high"):
        road = Road(
            rng=np.random.default_rng(42),
            density_level=density_level,
            mode="debug",
        )
        tm = TopologyManager(
            rng=np.random.default_rng(101),
            environment="urban",
            road=road,
        )
        cumulative_breaks = 0
        for step in range(1, 201):
            road.step()
            metrics = tm.update(step=step)
            cumulative_breaks += int(metrics["link_breaks"])
        total_breaks_by_density[density_level] = cumulative_breaks

    assert total_breaks_by_density["low"] <= total_breaks_by_density["medium"]
    assert total_breaks_by_density["medium"] <= total_breaks_by_density["high"]
    assert total_breaks_by_density["high"] > total_breaks_by_density["low"]


def test_link_survives_k_minus_1_consecutive_nlos_and_closes_on_kth(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """With k=2 at 400 m (in LOS horizon, beyond NLOS horizon), link survives 1 NLOS step and closes on 2nd."""
    from vanet_sim import channel

    vehicles = [
        Vehicle(veh_id=0, lane_index=0, x_m=100.0, y_m=0.0, speed_mps=0.0, desired_speed_mps=0.0),
        Vehicle(veh_id=1, lane_index=0, x_m=500.0, y_m=0.0, speed_mps=0.0, desired_speed_mps=0.0),
    ]
    tm = TopologyManager(
        rng=np.random.default_rng(42),
        environment="urban",
        link_nlos_persistence_k=2,
    )
    assert 153.0 < vehicles[0].distance_to_m(vehicles[1]) < tm.d_max_los_m

    # Steps 1..5: force LOS draws (p_los = 1.0 -> u_draw < 1.0 always True)
    monkeypatch.setattr(channel, "p_los", lambda *_args, **_kwargs: 1.0)
    for step in range(1, 6):
        res = tm.update(step=step, vehicles=vehicles)
        assert res["active_links"] == 1
        assert (0, 1) in tm.active_links
        assert tm.active_links[(0, 1)].nlos_streak == 0

    assert len(tm.active_links[(0, 1)].rx_samples_dbm) == 5

    # Step 6: 1st forced NLOS draw (p_los = 0.0 -> u_draw < 0.0 always False) -> survives (streak=1 < k=2)
    monkeypatch.setattr(channel, "p_los", lambda *_args, **_kwargs: 0.0)
    res_nlos_1 = tm.update(step=6, vehicles=vehicles)
    assert res_nlos_1["active_links"] == 1
    assert res_nlos_1["link_breaks"] == 0
    assert (0, 1) in tm.active_links
    assert tm.active_links[(0, 1)].nlos_streak == 1
    assert len(tm.active_links[(0, 1)].rx_samples_dbm) == 5

    # Step 7: 2nd consecutive forced NLOS draw -> closes (streak=2 >= k=2)
    res_nlos_2 = tm.update(step=7, vehicles=vehicles)
    assert res_nlos_2["active_links"] == 0
    assert res_nlos_2["link_breaks"] == 1
    assert (0, 1) not in tm.active_links
    assert tm.closed_links[-1].birth_step == 1
    assert tm.closed_links[-1].death_step == 7


def test_k1_is_current_behavior() -> None:
    """Default k=1 must match hard-decision link survival identically over 50 high-density steps."""
    from vanet_sim import channel
    from vanet_sim.topology import compute_midpoint_local_density_veh_per_m

    assert config.LINK_NLOS_PERSISTENCE_K == 1

    # Fresh run with TopologyManager default (k=1)
    rng_tm = np.random.default_rng(42)
    road_tm = Road(rng=rng_tm, density_level="high", mode="idm")
    tm = TopologyManager(rng=rng_tm, environment="urban", road=road_tm)
    step50_degree_tm = 0.0
    for step in range(1, 51):
        road_tm.step()
        res = tm.update(step=step)
        if step == 50:
            step50_degree_tm = float(res["mean_degree"])

    # Baseline run under same seed evaluating hard-decision rx_dbm >= RX_SENSITIVITY_DBM directly
    rng_ref = np.random.default_rng(42)
    road_ref = Road(rng=rng_ref, density_level="high", mode="idm")
    step50_degree_ref = 0.0
    for step in range(1, 51):
        road_ref.step()
        vehs = sorted(road_ref.vehicles, key=lambda v: v.veh_id)
        sorted_x_m = sorted(v.x_m for v in vehs)
        active_count = 0
        for idx_a in range(len(vehs)):
            for idx_b in range(idx_a + 1, len(vehs)):
                dist_m = vehs[idx_a].distance_to_m(vehs[idx_b])
                if dist_m > config.MAX_RANGE_M:
                    continue
                rho_veh_per_m = compute_midpoint_local_density_veh_per_m(
                    sorted_x_m, vehs[idx_a].x_m, vehs[idx_b].x_m
                )
                state = (
                    config.STATE_LOS
                    if float(rng_ref.random()) < channel.p_los(rho_veh_per_m, "urban")
                    else config.STATE_NLOS
                )
                rx_dbm = channel.rx_power_dbm(
                    dist_m, state=state, environment="urban", rng=rng_ref
                )
                if rx_dbm >= config.RX_SENSITIVITY_DBM:
                    active_count += 1
        if step == 50:
            step50_degree_ref = 2.0 * float(active_count) / float(len(vehs))

    assert step50_degree_tm == step50_degree_ref
