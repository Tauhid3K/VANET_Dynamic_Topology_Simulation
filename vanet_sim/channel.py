"""5.9 GHz V2X channel propagation model with density-dependent LOS probability.

Implements log-distance path loss with separate LOS and NLOS exponents and
intercepts, optional zero-mean Gaussian shadowing via an explicit
``numpy.random.Generator``, density-dependent line-of-sight probability, and
received signal power in dBm.
"""

from __future__ import annotations

import numpy as np

from vanet_sim import config


def _validate_rng(rng: np.random.Generator | None) -> None:
    """Validate that ``rng`` is either ``None`` or a ``numpy.random.Generator``."""
    if rng is not None and not isinstance(rng, np.random.Generator):
        raise TypeError("rng must be a numpy.random.Generator instance or None.")


def _validate_environment(environment: str) -> None:
    """Validate that ``environment`` is a configured propagation environment."""
    if environment not in config.LOS_DECAY_BY_ENV_M:
        raise ValueError(
            f"Unsupported environment {environment!r}; expected one of "
            f"{config.VALID_ENVIRONMENTS}."
        )


def _validate_distance_m(distance_m: float) -> float:
    """Validate non-negative ``distance_m`` (meters) and clamp to ``D_MIN_M``."""
    dist_val_m = float(distance_m)
    if np.isnan(dist_val_m) or dist_val_m < 0.0:
        raise ValueError(f"distance_m must be non-negative, got {distance_m!r}.")
    return max(dist_val_m, config.D_MIN_M)


def _sample_shadowing_db(rng: np.random.Generator | None) -> float:
    """Return log-normal shadowing sample in dB (0.0 dB when ``rng`` is ``None``)."""
    _validate_rng(rng)
    if rng is None:
        return config.ZERO_SHADOWING_DB
    return float(rng.normal(config.ZERO_SHADOWING_DB, config.SIGMA_DB))


def p_los(
    density_veh_per_m: float,
    environment: str = config.DEFAULT_ENVIRONMENT,
    rng: np.random.Generator | None = None,
    decay_multiplier: float = config.LOS_DECAY_MULTIPLIER,
) -> float:
    """Compute line-of-sight probability in (0, 1] from local vehicle density.

    Uses ``p_los = exp(-decay_env_m * density_veh_per_m)`` so higher local
    traffic density increases multi-vehicle occlusion, with faster decay in
    urban clutter than on open highway.

    Parameters
    ----------
    density_veh_per_m : float
        Local linear vehicle density across all lanes in vehicles per meter
        (veh/m, must be >= 0).
    environment : str, optional
        Propagation environment key (``"urban"`` or ``"highway"``).
    rng : numpy.random.Generator or None, optional
        Optional seeded random generator accepted for uniform channel API
        signatures (unused because ``p_los`` returns an analytical probability).
    decay_multiplier : float, optional
        Dimensionless positive scale applied to the environment decay length
        (m); ``1.0`` is the calibrated model, other values are for sensitivity
        sweeps only.

    Returns
    -------
    float
        Dimensionless LOS probability in ``(0.0, 1.0]``.
    """
    _validate_rng(rng)
    _validate_environment(environment)
    density_val_veh_per_m = float(density_veh_per_m)
    if np.isnan(density_val_veh_per_m) or density_val_veh_per_m < 0.0:
        raise ValueError(
            f"density_veh_per_m must be non-negative, got {density_veh_per_m!r}."
        )
    if decay_multiplier <= 0.0:
        raise ValueError(f"decay_multiplier must be > 0, got {decay_multiplier!r}.")
    decay_length_m = config.LOS_DECAY_BY_ENV_M[environment] * float(decay_multiplier)
    return float(np.exp(-decay_length_m * density_val_veh_per_m))


def los_path_loss_db(
    distance_m: float,
    environment: str = config.DEFAULT_ENVIRONMENT,
    rng: np.random.Generator | None = None,
) -> float:
    """Compute 5.9 GHz line-of-sight (LOS) path loss in dB.

    Evaluates ``10 * N_LOS * log10(max(distance_m, D_MIN_M)) + 20 * log10(f_GHz)
    + C_LOS_DB + shadowing_db``.

    Parameters
    ----------
    distance_m : float
        Euclidean inter-vehicle separation in meters (m, must be >= 0).
    environment : str, optional
        Propagation environment key (``"urban"`` or ``"highway"``).
    rng : numpy.random.Generator or None, optional
        If ``None``, deterministic 0 dB shadowing is used; if provided, draws
        shadowing from ``N(0, SIGMA_DB)`` in dB.

    Returns
    -------
    float
        Total LOS path loss in decibels (dB).
    """
    _validate_environment(environment)
    clamped_distance_m = _validate_distance_m(distance_m)
    shadowing_db = _sample_shadowing_db(rng)
    dist_term_db = (
        config.PATH_LOSS_DECADE_FACTOR_DB
        * config.N_LOS
        * float(np.log10(clamped_distance_m))
    )
    freq_term_db = config.FREQ_LOSS_DECADE_FACTOR_DB * float(
        np.log10(config.CARRIER_FREQ_GHZ)
    )
    return float(dist_term_db + freq_term_db + config.C_LOS_DB + shadowing_db)


def nlos_path_loss_db(
    distance_m: float,
    environment: str = config.DEFAULT_ENVIRONMENT,
    rng: np.random.Generator | None = None,
) -> float:
    """Compute 5.9 GHz non-line-of-sight (NLOS) path loss in dB.

    Evaluates ``10 * N_NLOS * log10(max(distance_m, D_MIN_M)) + 20 * log10(f_GHz)
    + C_NLOS_DB + shadowing_db``, where ``N_NLOS > N_LOS`` and
    ``C_NLOS_DB > C_LOS_DB``.

    Parameters
    ----------
    distance_m : float
        Euclidean inter-vehicle separation in meters (m, must be >= 0).
    environment : str, optional
        Propagation environment key (``"urban"`` or ``"highway"``).
    rng : numpy.random.Generator or None, optional
        If ``None``, deterministic 0 dB shadowing is used; if provided, draws
        shadowing from ``N(0, SIGMA_DB)`` in dB.

    Returns
    -------
    float
        Total NLOS path loss in decibels (dB).
    """
    _validate_environment(environment)
    clamped_distance_m = _validate_distance_m(distance_m)
    shadowing_db = _sample_shadowing_db(rng)
    dist_term_db = (
        config.PATH_LOSS_DECADE_FACTOR_DB
        * config.N_NLOS
        * float(np.log10(clamped_distance_m))
    )
    freq_term_db = config.FREQ_LOSS_DECADE_FACTOR_DB * float(
        np.log10(config.CARRIER_FREQ_GHZ)
    )
    return float(dist_term_db + freq_term_db + config.C_NLOS_DB + shadowing_db)


def path_loss_db(
    distance_m: float,
    state: str,
    environment: str = config.DEFAULT_ENVIRONMENT,
    rng: np.random.Generator | None = None,
) -> float:
    """Compute 5.9 GHz path loss in dB for channel state ``"LOS"`` or ``"NLOS"``.

    Parameters
    ----------
    distance_m : float
        Euclidean inter-vehicle separation in meters (m, must be >= 0).
    state : str
        Link propagation state: ``"LOS"`` or ``"NLOS"``.
    environment : str, optional
        Propagation environment key (``"urban"`` or ``"highway"``).
    rng : numpy.random.Generator or None, optional
        If ``None``, 0 dB shadowing is applied; if provided, draws Gaussian
        shadowing ``N(0, SIGMA_DB)`` in dB.

    Returns
    -------
    float
        Path loss in decibels (dB).
    """
    if state == config.STATE_LOS:
        return los_path_loss_db(distance_m=distance_m, environment=environment, rng=rng)
    if state == config.STATE_NLOS:
        return nlos_path_loss_db(
            distance_m=distance_m, environment=environment, rng=rng
        )
    raise ValueError(
        f"Unsupported channel state {state!r}; expected one of "
        f"{config.VALID_CHANNEL_STATES}."
    )


def compute_path_loss(
    distance_m: float,
    state: str,
    environment: str = config.DEFAULT_ENVIRONMENT,
    rng: np.random.Generator | None = None,
) -> float:
    """Compute path loss in dB (SKILL.md-compatible alias for ``path_loss_db``).

    Parameters
    ----------
    distance_m : float
        Euclidean inter-vehicle separation in meters (m, must be >= 0).
    state : str
        Link propagation state: ``"LOS"`` or ``"NLOS"``.
    environment : str, optional
        Propagation environment key (``"urban"`` or ``"highway"``).
    rng : numpy.random.Generator or None, optional
        Optional seeded ``numpy.random.Generator`` for shadowing in dB.

    Returns
    -------
    float
        Path loss in decibels (dB).
    """
    return path_loss_db(
        distance_m=distance_m, state=state, environment=environment, rng=rng
    )


def rx_power_dbm(
    distance_m: float,
    state: str = config.STATE_LOS,
    environment: str = config.DEFAULT_ENVIRONMENT,
    rng: np.random.Generator | None = None,
    tx_power_dbm: float = config.TX_POWER_DBM,
) -> float:
    """Compute received signal power in dBm from transmit power minus path loss.

    Parameters
    ----------
    distance_m : float
        Euclidean inter-vehicle separation in meters (m, must be >= 0).
    state : str, optional
        Link propagation state: ``"LOS"`` or ``"NLOS"`` (defaults to ``"LOS"``).
    environment : str, optional
        Propagation environment key (``"urban"`` or ``"highway"``).
    rng : numpy.random.Generator or None, optional
        If ``None``, 0 dB shadowing is applied; if provided, draws Gaussian
        shadowing ``N(0, SIGMA_DB)`` in dB.
    tx_power_dbm : float, optional
        Transmit power in dBm (defaults to ``config.TX_POWER_DBM`` = 23.0 dBm).

    Returns
    -------
    float
        Received signal power in dBm.
    """
    loss_db = path_loss_db(
        distance_m=distance_m, state=state, environment=environment, rng=rng
    )
    return float(tx_power_dbm - loss_db)
