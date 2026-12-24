"""Unit tests for 5.9 GHz V2X channel propagation and LOS probability models."""

from __future__ import annotations

import math

import numpy as np
import pytest

from vanet_sim import channel, config


def test_path_loss_strictly_increasing_in_distance_los_and_nlos() -> None:
    """Deterministic path loss (rng=None) must strictly increase with distance."""
    distances_m = [1.0, 2.0, 5.0, 10.0, 25.0, 50.0, 100.0, 250.0, 500.0, 1000.0, 1500.0]

    los_losses_db = [channel.los_path_loss_db(d_m, rng=None) for d_m in distances_m]
    nlos_losses_db = [channel.nlos_path_loss_db(d_m, rng=None) for d_m in distances_m]

    for idx in range(len(distances_m) - 1):
        assert los_losses_db[idx + 1] > los_losses_db[idx]
        assert nlos_losses_db[idx + 1] > nlos_losses_db[idx]
        assert channel.path_loss_db(distances_m[idx + 1], "LOS") > channel.path_loss_db(
            distances_m[idx], "LOS"
        )
        assert channel.path_loss_db(
            distances_m[idx + 1], "NLOS"
        ) > channel.path_loss_db(distances_m[idx], "NLOS")
        assert channel.rx_power_dbm(distances_m[idx + 1], "LOS") < channel.rx_power_dbm(
            distances_m[idx], "LOS"
        )


def test_p_los_bounds_and_strictly_decreasing_in_density() -> None:
    """p_los must lie in (0, 1] and strictly decrease as local density grows."""
    densities_veh_per_m = [0.0, 0.001, 0.005, 0.01, 0.02, 0.04, 0.08, 0.15]

    for env in (config.ENV_URBAN, config.ENV_HIGHWAY):
        probs = [channel.p_los(d_veh_per_m, environment=env) for d_veh_per_m in densities_veh_per_m]
        assert probs[0] == pytest.approx(1.0)
        for prob in probs:
            assert 0.0 < prob <= 1.0
        for idx in range(len(probs) - 1):
            assert probs[idx + 1] < probs[idx]


def test_p_los_urban_less_than_highway_at_same_density() -> None:
    """Urban environment must yield strictly lower LOS probability than highway."""
    positive_densities_veh_per_m = [0.002, 0.008, 0.02, 0.05, 0.10]

    for density_veh_per_m in positive_densities_veh_per_m:
        prob_urban = channel.p_los(density_veh_per_m, environment="urban")
        prob_highway = channel.p_los(density_veh_per_m, environment="highway")
        assert prob_urban < prob_highway


def test_hand_computed_path_loss_against_formula() -> None:
    """Verify exact numerical match against hand-evaluated 5.9 GHz path loss at 100 m.

    Hand calculation at d = 100 m, f = 5.9 GHz, rng = None (0 dB shadowing):
      log10(100) = 2.0
      20 * log10(5.9) = 15.417040232801972 dB
      LOS  (n_LOS=2.0,  C_LOS=40.8 dB):  10*2.0*2.0 + 15.417040232801972 + 40.8 = 96.21704023280197 dB
      NLOS (n_NLOS=2.5, C_NLOS=43.0 dB): 10*2.5*2.0 + 15.417040232801972 + 43.0 = 108.41704023280197 dB
      Rx LOS  (Tx = 23.0 dBm): 23.0 - 96.21704023280197  = -73.21704023280197 dBm
      Rx NLOS (Tx = 23.0 dBm): 23.0 - 108.41704023280197 = -85.41704023280197 dBm
    """
    distance_m = 100.0
    expected_freq_term_db = 20.0 * math.log10(5.9)
    expected_los_db = 40.0 + expected_freq_term_db + 40.8
    expected_nlos_db = 50.0 + expected_freq_term_db + 43.0
    expected_rx_los_dbm = 23.0 - expected_los_db
    expected_rx_nlos_dbm = 23.0 - expected_nlos_db

    assert expected_los_db == pytest.approx(96.21704023280197, rel=1e-12)
    assert expected_nlos_db == pytest.approx(108.41704023280197, rel=1e-12)
    assert channel.los_path_loss_db(distance_m, rng=None) == pytest.approx(
        expected_los_db, rel=1e-12
    )
    assert channel.nlos_path_loss_db(distance_m, rng=None) == pytest.approx(
        expected_nlos_db, rel=1e-12
    )
    assert channel.rx_power_dbm(distance_m, state="LOS", rng=None) == pytest.approx(
        expected_rx_los_dbm, rel=1e-12
    )
    assert channel.rx_power_dbm(distance_m, state="NLOS", rng=None) == pytest.approx(
        expected_rx_nlos_dbm, rel=1e-12
    )


def test_link_viability_matches_recalibrated_horizon_regimes() -> None:
    """Qualitative link viability across distance must match hardcoded -90.0 dBm horizon regimes."""
    hardcoded_sensitivity_dbm = -90.0
    expected_triples: tuple[tuple[float, str, bool], ...] = (
        (50.0, "LOS", True),
        (50.0, "NLOS", True),
        (100.0, "LOS", True),
        (100.0, "NLOS", True),
        (200.0, "LOS", True),
        (200.0, "NLOS", False),
        (400.0, "LOS", True),
        (400.0, "NLOS", False),
        (600.0, "LOS", True),
        (600.0, "NLOS", False),
        (1000.0, "LOS", False),
        (1000.0, "NLOS", False),
    )

    for distance_m, state, expected_viable in expected_triples:
        actual_rx_dbm = channel.rx_power_dbm(distance_m, state=state, rng=None)
        actual_viable = actual_rx_dbm >= hardcoded_sensitivity_dbm
        assert actual_viable is expected_viable, (
            f"Mismatch at ({distance_m} m, {state}): rx={actual_rx_dbm:.2f} dBm, "
            f"expected viable={expected_viable}"
        )


def test_rng_determinism_and_zero_shadowing_when_none() -> None:
    """Identical seeds must reproduce shadowing draws; rng=None must give 0 dB shadowing."""
    distance_m = 75.0
    rng_a = np.random.default_rng(42)
    rng_b = np.random.default_rng(42)
    rng_other = np.random.default_rng(999)

    draws_a_db = [channel.path_loss_db(distance_m, "LOS", rng=rng_a) for _ in range(10)]
    draws_b_db = [channel.path_loss_db(distance_m, "LOS", rng=rng_b) for _ in range(10)]
    draws_other_db = [
        channel.path_loss_db(distance_m, "LOS", rng=rng_other) for _ in range(10)
    ]

    assert draws_a_db == draws_b_db
    assert draws_a_db != draws_other_db

    mean_loss_db = channel.path_loss_db(distance_m, "LOS", rng=None)
    assert channel.los_path_loss_db(distance_m) == mean_loss_db
    assert any(draw_db != mean_loss_db for draw_db in draws_a_db)

    # Empirical shadowing distribution check over 4000 draws
    rng_bulk = np.random.default_rng(12345)
    residuals_db = np.array(
        [
            channel.los_path_loss_db(distance_m, rng=rng_bulk) - mean_loss_db
            for _ in range(4000)
        ]
    )
    assert float(np.mean(residuals_db)) == pytest.approx(0.0, abs=0.15)
    assert float(np.std(residuals_db)) == pytest.approx(config.SIGMA_DB, rel=0.06)


def test_nlos_loss_exceeds_los_loss_at_identical_distance() -> None:
    """NLOS path loss must strictly exceed LOS path loss at every identical distance."""
    distances_m = [0.2, 1.0, 5.0, 20.0, 100.0, 300.0, 1000.0, 1500.0]

    for d_m in distances_m:
        assert channel.nlos_path_loss_db(d_m, rng=None) > channel.los_path_loss_db(
            d_m, rng=None
        )
        assert channel.rx_power_dbm(d_m, "NLOS", rng=None) < channel.rx_power_dbm(
            d_m, "LOS", rng=None
        )

        # Even with stochastic shadowing under identical RNG draw, NLOS > LOS
        rng_los = np.random.default_rng(77)
        rng_nlos = np.random.default_rng(77)
        assert channel.nlos_path_loss_db(
            d_m, rng=rng_nlos
        ) > channel.los_path_loss_db(d_m, rng=rng_los)


def test_input_validation_and_min_distance_clamp() -> None:
    """Sub-meter distances clamp to D_MIN_M; invalid inputs raise explicit errors."""
    assert channel.los_path_loss_db(0.0) == channel.los_path_loss_db(config.D_MIN_M)
    assert channel.los_path_loss_db(0.4) == channel.los_path_loss_db(config.D_MIN_M)

    with pytest.raises(ValueError):
        channel.los_path_loss_db(-1.0)
    with pytest.raises(ValueError):
        channel.p_los(-0.01)
    with pytest.raises(ValueError):
        channel.p_los(0.01, environment="suburban")
    with pytest.raises(ValueError):
        channel.path_loss_db(50.0, state="MULTIPATH")
    with pytest.raises(TypeError):
        channel.los_path_loss_db(50.0, rng=42)  # type: ignore[arg-type]


def test_p_los_decay_multiplier_default_is_identity() -> None:
    """decay_multiplier=1.0 (the default) must equal the calibrated model; 2.0 squares p_los."""
    density_veh_per_m = 0.01
    baseline = channel.p_los(density_veh_per_m, "urban")
    assert channel.p_los(density_veh_per_m, "urban", decay_multiplier=1.0) == baseline
    assert config.LOS_DECAY_MULTIPLIER == 1.0
    assert config.LOS_DECAY_URBAN_M == 35.0
    assert channel.p_los(density_veh_per_m, "urban", decay_multiplier=2.0) == pytest.approx(
        baseline**2
    )
    with pytest.raises(ValueError):
        channel.p_los(density_veh_per_m, "urban", decay_multiplier=0.0)
