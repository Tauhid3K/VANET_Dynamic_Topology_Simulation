"""Vehicle state representation and Intelligent Driver Model (IDM) kinematics.

All spatial quantities are in meters (_m), temporal quantities in seconds (_s),
velocities in meters per second (_mps), and accelerations in meters per second
squared (_mps2).
"""

from __future__ import annotations

from dataclasses import dataclass
import math

import numpy as np

from vanet_sim import config


def compute_idm_acceleration_mps2(
    speed_mps: float,
    desired_speed_mps: float,
    gap_m: float | None,
    leader_speed_mps: float | None,
) -> float:
    """Compute longitudinal IDM car-following acceleration in m/s^2.

    Implements the continuous Intelligent Driver Model (Treiber, Hennecke &
    Helbing, 2000):
      a_idm = a * [1 - (v / v0)^delta - (s*(v, dv) / s)^2]
      s*(v, dv) = s0 + max(0, v * T + v * dv / (2 * sqrt(a * b)))

    Parameters
    ----------
    speed_mps : float
        Current follower longitudinal speed in meters per second (m/s, >= 0).
    desired_speed_mps : float
        Desired free-flow longitudinal speed in meters per second (m/s, >= 0).
    gap_m : float or None
        Net bumper-to-bumper longitudinal gap to the same-lane leader in meters
        (m), or ``None`` when no leader is present ahead on the road segment.
    leader_speed_mps : float or None
        Current longitudinal speed of the same-lane leader in meters per second
        (m/s), or ``None`` when no leader is present.

    Returns
    -------
    float
        Longitudinal acceleration in meters per second squared (m/s^2).
    """
    if speed_mps < config.MIN_SPEED_MPS:
        raise ValueError(f"speed_mps must be >= 0.0 m/s, got {speed_mps!r}.")
    if desired_speed_mps < config.MIN_SPEED_MPS:
        raise ValueError(
            f"desired_speed_mps must be >= 0.0 m/s, got {desired_speed_mps!r}."
        )

    if desired_speed_mps == config.MIN_SPEED_MPS:
        if speed_mps == config.MIN_SPEED_MPS:
            return 0.0
        return float(-config.IDM_COMFORT_DECEL_MPS2)

    free_road_term = 1.0 - (speed_mps / desired_speed_mps) ** config.IDM_ACCEL_EXPONENT

    if (
        gap_m is None
        or leader_speed_mps is None
        or gap_m >= config.LEADER_FALLBACK_GAP_M
    ):
        return float(config.IDM_MAX_ACCEL_MPS2 * free_road_term)

    approaching_rate_mps = speed_mps - leader_speed_mps
    braking_denom_mps2 = 2.0 * math.sqrt(
        config.IDM_MAX_ACCEL_MPS2 * config.IDM_COMFORT_DECEL_MPS2
    )
    dynamic_gap_term_m = (
        speed_mps * config.IDM_TIME_HEADWAY_S
        + (speed_mps * approaching_rate_mps) / braking_denom_mps2
    )
    desired_gap_m = config.IDM_MIN_GAP_M + max(0.0, dynamic_gap_term_m)
    safe_gap_m = max(float(gap_m), float(np.finfo(float).eps))
    interaction_term = (desired_gap_m / safe_gap_m) ** 2

    return float(config.IDM_MAX_ACCEL_MPS2 * (free_road_term - interaction_term))


@dataclass
class Vehicle:
    """Single road-constrained vehicle on a multi-lane 1D highway.

    Attributes
    ----------
    veh_id : int
        Unique monotonically increasing integer vehicle identifier.
    lane_index : int
        Zero-based lane index in ``[0, NUM_LANES - 1]``.
    x_m : float
        Longitudinal front-bumper coordinate along the highway in meters (m).
    y_m : float
        Lateral lane-centerline coordinate in meters (m).
    speed_mps : float
        Longitudinal speed in meters per second (m/s, >= 0).
    desired_speed_mps : float
        IDM desired free-flow cruise speed in meters per second (m/s, >= 0).
    length_m : float
        Physical vehicle body length in meters (m).
    """

    veh_id: int
    lane_index: int
    x_m: float
    y_m: float
    speed_mps: float
    desired_speed_mps: float
    length_m: float = config.VEHICLE_LENGTH_M

    def distance_to_m(self, other: Vehicle) -> float:
        """Compute 2D Euclidean separation to another vehicle in meters (m).

        Parameters
        ----------
        other : Vehicle
            Target vehicle on the highway.

        Returns
        -------
        float
            Euclidean distance in meters (m).
        """
        dx_m = self.x_m - other.x_m
        dy_m = self.y_m - other.y_m
        return float(math.hypot(dx_m, dy_m))

    def compute_acceleration_mps2(
        self,
        leader: Vehicle | None,
        mode: str = config.DEFAULT_MODE,
    ) -> float:
        """Compute longitudinal acceleration in m/s^2 for the given mobility mode.

        Parameters
        ----------
        leader : Vehicle or None
            Immediate same-lane leader ahead (``leader.x_m > self.x_m``), or
            ``None`` if this vehicle leads its lane.
        mode : str, optional
            ``"idm"`` for IDM car-following or ``"debug"`` for constant speed.

        Returns
        -------
        float
            Longitudinal acceleration in meters per second squared (m/s^2).
        """
        if mode not in config.VALID_MODES:
            raise ValueError(
                f"Unsupported mobility mode {mode!r}; expected one of "
                f"{config.VALID_MODES}."
            )
        if mode == config.MODE_DEBUG:
            return 0.0

        if leader is None:
            return compute_idm_acceleration_mps2(
                speed_mps=self.speed_mps,
                desired_speed_mps=self.desired_speed_mps,
                gap_m=None,
                leader_speed_mps=None,
            )

        net_gap_m = leader.x_m - self.x_m - leader.length_m
        return compute_idm_acceleration_mps2(
            speed_mps=self.speed_mps,
            desired_speed_mps=self.desired_speed_mps,
            gap_m=net_gap_m,
            leader_speed_mps=leader.speed_mps,
        )

    def step_kinematics(
        self,
        accel_mps2: float,
        dt_s: float = config.DT_S,
    ) -> None:
        """Advance longitudinal position (m) and speed (m/s) over ``dt_s`` (s).

        Uses ballistic constant-acceleration integration with analytical
        standstill clamping at ``MIN_SPEED_MPS = 0.0`` m/s (Treiber & Kesting)
        so velocities and forward displacements are strictly non-negative.

        Parameters
        ----------
        accel_mps2 : float
            Longitudinal acceleration during the step in m/s^2.
        dt_s : float, optional
            Integration timestep in seconds (s, must be > 0).
        """
        if dt_s <= 0.0:
            raise ValueError(f"dt_s must be positive, got {dt_s!r}.")

        candidate_speed_mps = self.speed_mps + accel_mps2 * dt_s
        if candidate_speed_mps >= config.MIN_SPEED_MPS:
            displacement_m = (
                self.speed_mps * dt_s + 0.5 * accel_mps2 * (dt_s * dt_s)
            )
            self.speed_mps = float(candidate_speed_mps)
        else:
            # accel_mps2 < 0: vehicle decelerates smoothly to rest within dt_s
            displacement_m = -0.5 * (self.speed_mps * self.speed_mps) / accel_mps2
            self.speed_mps = float(config.MIN_SPEED_MPS)

        self.x_m = float(self.x_m + displacement_m)
