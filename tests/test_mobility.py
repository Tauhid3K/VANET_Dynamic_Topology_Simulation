"""Unit tests for Vehicle IDM kinematics and Road count-locked mobility."""

from __future__ import annotations

import numpy as np
import pytest

from vanet_sim import config
from vanet_sim.mobility import Road
from vanet_sim.vehicle import Vehicle


@pytest.mark.parametrize("density_level", ["low", "medium", "high"])
def test_idm_no_collision_and_non_negative_velocities(density_level: str) -> None:
    """Over 600 steps at each density, same-lane net gap >= 1.0 m and v >= 0 m/s."""
    rng = np.random.default_rng(42)
    road = Road(rng=rng, density_level=density_level, mode="idm")
    min_allowed_gap_m = 1.0

    for _ in range(600):
        road.step()
        for veh in road.vehicles:
            assert veh.speed_mps >= 0.0

        for lane_index in range(road.num_lanes):
            lane_vehs = road.lane_vehicles_sorted(lane_index)
            for idx in range(len(lane_vehs) - 1):
                follower = lane_vehs[idx]
                leader = lane_vehs[idx + 1]
                net_gap_m = leader.x_m - follower.x_m - leader.length_m
                assert net_gap_m >= min_allowed_gap_m, (
                    f"Collision/near-collision on lane {lane_index} at step "
                    f"{road.step_count}: gap={net_gap_m:.3f} m"
                )


def test_idm_single_lane_braking_no_collision() -> None:
    """Fast follower approaching slow leader on a single lane must brake without colliding."""
    rng = np.random.default_rng(7)
    road = Road(rng=rng, num_lanes=1, target_vehicles=0, mode="idm")
    slow_leader = Vehicle(
        veh_id=0,
        lane_index=0,
        x_m=120.0,
        y_m=0.0,
        speed_mps=8.0,
        desired_speed_mps=8.0,
    )
    fast_follower = Vehicle(
        veh_id=1,
        lane_index=0,
        x_m=50.0,
        y_m=0.0,
        speed_mps=32.0,
        desired_speed_mps=32.0,
    )
    road.vehicles = [fast_follower, slow_leader]
    road.next_veh_id = 2
    road.total_spawned = 2

    for _ in range(300):
        road.step()
        assert fast_follower.speed_mps >= 0.0
        assert slow_leader.speed_mps >= 0.0
        if slow_leader in road.vehicles and fast_follower in road.vehicles:
            net_gap_m = slow_leader.x_m - fast_follower.x_m - slow_leader.length_m
            assert net_gap_m >= 1.0


@pytest.mark.parametrize("density_level", ["low", "medium", "high"])
def test_count_locked_density_within_plus_minus_one_steady_state(
    density_level: str,
) -> None:
    """n_vehicles must remain within +/-1 of target across final 300 of 600 steps."""
    rng = np.random.default_rng(42)
    road = Road(rng=rng, density_level=density_level, mode="idm")
    expected_target = config.DENSITY_VEHICLE_COUNTS[density_level]

    for step_idx in range(1, 601):
        road.step()
        if step_idx > 300:
            assert abs(road.n_vehicles - expected_target) <= 1, (
                f"Density {density_level} drifted at step {step_idx}: "
                f"n_vehicles={road.n_vehicles}, target={expected_target}"
            )


def test_determinism_same_seed_identical_positions_after_100_steps() -> None:
    """Identical RNG seeds must produce identical vehicle trajectories after 100 steps."""
    road_a = Road(rng=np.random.default_rng(1234), density_level="high", mode="idm")
    road_b = Road(rng=np.random.default_rng(1234), density_level="high", mode="idm")
    road_c = Road(rng=np.random.default_rng(9876), density_level="high", mode="idm")

    for _ in range(100):
        road_a.step()
        road_b.step()
        road_c.step()

    state_a = [
        (v.veh_id, v.lane_index, v.x_m, v.y_m, v.speed_mps) for v in road_a.vehicles
    ]
    state_b = [
        (v.veh_id, v.lane_index, v.x_m, v.y_m, v.speed_mps) for v in road_b.vehicles
    ]
    state_c = [
        (v.veh_id, v.lane_index, v.x_m, v.y_m, v.speed_mps) for v in road_c.vehicles
    ]

    assert state_a == state_b
    assert state_a != state_c


def test_despawn_and_spawn_accounting_conservation() -> None:
    """Vehicles crossing ROAD_LENGTH_M must despawn and total_spawned - total_despawned == n_vehicles."""
    rng = np.random.default_rng(42)
    road = Road(rng=rng, density_level="medium", mode="idm")

    # Place front-most vehicle 1 m before ROAD_LENGTH_M so it crosses on step 1
    front_veh = max(road.vehicles, key=lambda item: item.x_m)
    front_veh.x_m = road.road_length_m - 1.0
    front_veh.speed_mps = 28.0
    exiting_veh_id = front_veh.veh_id

    road.step()
    active_ids_after_step_1 = {veh.veh_id for veh in road.vehicles}
    assert exiting_veh_id not in active_ids_after_step_1
    assert road.total_despawned >= 1
    assert road.total_spawned - road.total_despawned == road.n_vehicles

    for _ in range(599):
        road.step()
        assert all(
            config.ROAD_ORIGIN_M <= veh.x_m <= road.road_length_m
            for veh in road.vehicles
        )
        assert road.total_spawned - road.total_despawned == road.n_vehicles

    assert road.total_despawned > 20


def test_spatial_density_is_approximately_uniform() -> None:
    """Post-warmup longitudinal vehicle-step counts across 10 x-bins must not cluster >3x mean."""
    rng = np.random.default_rng(42)
    road = Road(rng=rng, density_level="medium", mode="idm")
    num_bins = 10
    bin_width_m = road.road_length_m / float(num_bins)
    bin_counts = np.zeros(num_bins, dtype=int)

    for step_idx in range(1, 601):
        road.step()
        if step_idx <= 200:
            continue
        for veh in road.vehicles:
            bin_idx = min(num_bins - 1, int(veh.x_m / bin_width_m))
            bin_counts[bin_idx] += 1

    mean_bin_count = float(np.mean(bin_counts))
    counts_list = bin_counts.tolist()
    assert all(count > 0 for count in counts_list), (
        f"Empty x-bin detected; bin_counts={counts_list}, mean={mean_bin_count:.2f}"
    )
    assert all(float(count) <= 3.0 * mean_bin_count for count in counts_list), (
        f"Spatial clustering exceeded 3.0x mean; bin_counts={counts_list}, "
        f"mean={mean_bin_count:.2f}, max_ratio={float(np.max(bin_counts)) / mean_bin_count:.2f}"
    )
