"""Multi-lane 1D highway mobility manager with count-locked spawn/despawn.

Couples per-lane IDM car-following with open-boundary departures at
``ROAD_LENGTH_M`` and same-frame queued entrance spawns at ``x_m = 0.0`` m
whenever entrance headway permits, locking active vehicle count tightly to
the selected traffic density regime.
"""

from __future__ import annotations

import logging

import numpy as np

from vanet_sim import config
from vanet_sim.vehicle import Vehicle

logger = logging.getLogger(__name__)


class Road:
    """Multi-lane unidirectional 1D highway with count-locked vehicle flow.

    Parameters
    ----------
    rng : numpy.random.Generator
        Explicit seeded random number generator (no module/global RNG).
    density_level : str, optional
        Traffic density key in ``{"low", "medium", "high"}``.
    mode : str, optional
        Kinematics mode: ``"idm"`` (default) or ``"debug"`` (constant speed).
    road_length_m : float, optional
        Highway segment length in meters (m).
    num_lanes : int, optional
        Number of parallel unidirectional lanes.
    lane_width_m : float, optional
        Center-to-center lateral lane spacing in meters (m).
    target_vehicles : int or None, optional
        Optional override for target active vehicle count; defaults to
        ``config.DENSITY_VEHICLE_COUNTS[density_level]``.
    """

    def __init__(
        self,
        rng: np.random.Generator,
        density_level: str = config.DEFAULT_DENSITY,
        mode: str = config.DEFAULT_MODE,
        road_length_m: float = config.ROAD_LENGTH_M,
        num_lanes: int = config.NUM_LANES,
        lane_width_m: float = config.LANE_WIDTH_M,
        target_vehicles: int | None = None,
    ) -> None:
        if not isinstance(rng, np.random.Generator):
            raise TypeError("rng must be an explicit numpy.random.Generator instance.")
        if mode not in config.VALID_MODES:
            raise ValueError(
                f"Unsupported mode {mode!r}; expected one of {config.VALID_MODES}."
            )
        if road_length_m <= config.ROAD_ORIGIN_M:
            raise ValueError(f"road_length_m must be > 0.0 m, got {road_length_m!r}.")
        if num_lanes < 1:
            raise ValueError(f"num_lanes must be >= 1, got {num_lanes!r}.")
        if lane_width_m <= 0.0:
            raise ValueError(f"lane_width_m must be > 0.0 m, got {lane_width_m!r}.")

        if target_vehicles is None:
            if density_level not in config.DENSITY_VEHICLE_COUNTS:
                raise ValueError(
                    f"Unsupported density_level {density_level!r}; expected one of "
                    f"{config.ORDERED_DENSITIES}."
                )
            resolved_target = config.DENSITY_VEHICLE_COUNTS[density_level]
        else:
            if target_vehicles < 0:
                raise ValueError(
                    f"target_vehicles must be >= 0, got {target_vehicles!r}."
                )
            resolved_target = int(target_vehicles)

        self.rng: np.random.Generator = rng
        self.density_level: str = density_level
        self.mode: str = mode
        self.road_length_m: float = float(road_length_m)
        self.num_lanes: int = int(num_lanes)
        self.lane_width_m: float = float(lane_width_m)
        self.target_vehicles: int = resolved_target

        self.vehicles: list[Vehicle] = []
        self.next_veh_id: int = 0
        self.total_spawned: int = 0
        self.total_despawned: int = 0
        self.pending_spawn_lanes: list[int] = []
        self.step_count: int = 0
        self.time_s: float = 0.0

        self._initialize_vehicles()

    @property
    def pending_spawns(self) -> int:
        """Return count of vehicles currently queued to spawn at x_m = 0.0 m."""
        return len(self.pending_spawn_lanes)

    @property
    def n_vehicles(self) -> int:
        """Return current active vehicle count (dimensionless integer)."""
        return len(self.vehicles)

    def _sample_desired_speed_mps(self) -> float:
        """Draw a vehicle's desired free-flow speed in m/s from ``self.rng``."""
        if self.mode == config.MODE_DEBUG:
            return float(config.DEBUG_CONSTANT_SPEED_MPS)
        low_mps = max(
            config.IDM_MIN_DESIRED_SPEED_MPS,
            config.IDM_DESIRED_SPEED_MPS - config.IDM_SPEED_SPREAD_MPS,
        )
        high_mps = config.IDM_DESIRED_SPEED_MPS + config.IDM_SPEED_SPREAD_MPS
        return float(self.rng.uniform(low_mps, high_mps))

    def _initialize_vehicles(self) -> None:
        """Populate initial staggered multi-lane vehicle positions along [0, L]."""
        if self.target_vehicles == 0:
            return

        slot_width_m = self.road_length_m / float(self.target_vehicles)
        usable_margin_m = min(
            config.SPAWN_MIN_HEADWAY_M,
            0.5 * slot_width_m - config.VEHICLE_LENGTH_M,
        )
        jitter_bound_m = max(0.0, 0.5 * usable_margin_m)

        # Sample positions and desired speeds first, then cap initial speeds safely
        draft_entries: list[tuple[int, float, float]] = []
        for idx in range(self.target_vehicles):
            lane_index = idx % self.num_lanes
            midpoint_x_m = (float(idx) + 0.5) * slot_width_m
            if jitter_bound_m > 0.0:
                offset_m = float(self.rng.uniform(-jitter_bound_m, jitter_bound_m))
            else:
                offset_m = 0.0
            x_m = min(
                self.road_length_m,
                max(config.ROAD_ORIGIN_M, midpoint_x_m + offset_m),
            )
            desired_speed_mps = self._sample_desired_speed_mps()
            draft_entries.append((lane_index, x_m, desired_speed_mps))

        created_by_lane: dict[int, list[Vehicle]] = {
            lane_idx: [] for lane_idx in range(self.num_lanes)
        }
        for lane_index, x_m, desired_speed_mps in draft_entries:
            y_m = float(lane_index) * self.lane_width_m
            veh = Vehicle(
                veh_id=self.next_veh_id,
                lane_index=lane_index,
                x_m=x_m,
                y_m=y_m,
                speed_mps=desired_speed_mps,
                desired_speed_mps=desired_speed_mps,
            )
            self.next_veh_id += 1
            self.total_spawned += 1
            self.vehicles.append(veh)
            created_by_lane[lane_index].append(veh)

        # Ensure initial speeds respect IDM safe headway behind same-lane leaders
        if self.mode == config.MODE_IDM:
            for lane_vehicles in created_by_lane.values():
                lane_vehicles.sort(key=lambda item: item.x_m)
                for idx in range(len(lane_vehicles) - 2, -1, -1):
                    follower = lane_vehicles[idx]
                    leader = lane_vehicles[idx + 1]
                    gap_m = leader.x_m - follower.x_m - leader.length_m
                    safe_speed_mps = max(
                        config.MIN_SPEED_MPS,
                        (gap_m - config.IDM_MIN_GAP_M) / config.IDM_TIME_HEADWAY_S,
                    )
                    follower.speed_mps = float(
                        min(follower.desired_speed_mps, safe_speed_mps)
                    )

    def lane_vehicles_sorted(self, lane_index: int) -> list[Vehicle]:
        """Return vehicles in ``lane_index`` sorted by ascending ``x_m`` (m).

        Parameters
        ----------
        lane_index : int
            Zero-based lane index.

        Returns
        -------
        list[Vehicle]
            Vehicles in the specified lane ordered from rear to front.
        """
        if not 0 <= lane_index < self.num_lanes:
            raise ValueError(
                f"lane_index {lane_index} out of range [0, {self.num_lanes - 1}]."
            )
        in_lane = [veh for veh in self.vehicles if veh.lane_index == lane_index]
        in_lane.sort(key=lambda veh: (veh.x_m, veh.veh_id))
        return in_lane

    def _attempt_queued_spawns(self) -> int:
        """Spawn queued vehicles at ``x_m = 0.0`` m in their pre-assigned random lanes.

        If a queued vehicle's randomly chosen lane has entrance headway below
        ``SPAWN_MIN_HEADWAY_M``, it remains queued for that same lane rather
        than diverting to another lane.
        """
        spawned_now = 0
        remaining_queue: list[int] = []

        for chosen_lane in self.pending_spawn_lanes:
            lane_vehs = self.lane_vehicles_sorted(chosen_lane)
            if not lane_vehs:
                entrance_gap_m = config.LEADER_FALLBACK_GAP_M
                rear_leader = None
            else:
                rear_leader = lane_vehs[0]
                entrance_gap_m = (
                    rear_leader.x_m - config.ROAD_ORIGIN_M - rear_leader.length_m
                )

            if entrance_gap_m < config.SPAWN_MIN_HEADWAY_M:
                remaining_queue.append(chosen_lane)
                continue

            desired_speed_mps = self._sample_desired_speed_mps()
            if self.mode == config.MODE_DEBUG or rear_leader is None:
                init_speed_mps = desired_speed_mps
            else:
                safe_eq_speed_mps = max(
                    config.MIN_SPEED_MPS,
                    (entrance_gap_m - config.IDM_MIN_GAP_M) / config.IDM_TIME_HEADWAY_S,
                )
                init_speed_mps = float(
                    min(
                        desired_speed_mps,
                        rear_leader.speed_mps,
                        safe_eq_speed_mps,
                    )
                )

            entrant = Vehicle(
                veh_id=self.next_veh_id,
                lane_index=chosen_lane,
                x_m=config.ROAD_ORIGIN_M,
                y_m=float(chosen_lane) * self.lane_width_m,
                speed_mps=init_speed_mps,
                desired_speed_mps=desired_speed_mps,
            )
            self.vehicles.append(entrant)
            self.next_veh_id += 1
            self.total_spawned += 1
            spawned_now += 1

        self.pending_spawn_lanes = remaining_queue
        return spawned_now

    def step(self, dt_s: float = config.DT_S) -> list[Vehicle]:
        """Advance all vehicles by one timestep ``dt_s`` (s) with spawn/despawn.

        Evaluates per-lane IDM accelerations synchronously from the pre-step
        state, integrates vehicle kinematics, despawns vehicles with
        ``x_m > road_length_m`` (assigning each replacement a uniformly random
        lane via ``self.rng``), and spawns queued entrants at ``x_m = 0.0`` m
        once their assigned lane's entrance headway is at least
        ``SPAWN_MIN_HEADWAY_M``.

        Parameters
        ----------
        dt_s : float, optional
            Simulation timestep in seconds (s, defaults to ``config.DT_S``).

        Returns
        -------
        list[Vehicle]
            Snapshot list of active vehicles on the road at the end of the step.
        """
        if dt_s <= 0.0:
            raise ValueError(f"dt_s must be > 0.0 s, got {dt_s!r}.")

        # 1. Synchronous per-lane acceleration calculation
        accels_by_id_mps2: dict[int, float] = {}
        for lane_index in range(self.num_lanes):
            lane_vehs = self.lane_vehicles_sorted(lane_index)
            for idx, veh in enumerate(lane_vehs):
                leader = lane_vehs[idx + 1] if idx + 1 < len(lane_vehs) else None
                accels_by_id_mps2[veh.veh_id] = veh.compute_acceleration_mps2(
                    leader=leader, mode=self.mode
                )

        # 2. Synchronous kinematic update
        for veh in self.vehicles:
            veh.step_kinematics(accel_mps2=accels_by_id_mps2[veh.veh_id], dt_s=dt_s)

        # 3. Despawn vehicles crossing past road_length_m and queue random-lane spawns
        remaining_vehicles: list[Vehicle] = []
        exited_count = 0
        for veh in self.vehicles:
            if veh.x_m > self.road_length_m:
                exited_count += 1
            else:
                remaining_vehicles.append(veh)

        if exited_count > 0:
            self.vehicles = remaining_vehicles
            self.total_despawned += exited_count
            for _ in range(exited_count):
                chosen_lane = int(self.rng.integers(0, self.num_lanes))
                self.pending_spawn_lanes.append(chosen_lane)

        # 4. Release queued spawns at x_m = 0.0 m whose assigned lane is clear
        if self.pending_spawn_lanes:
            self._attempt_queued_spawns()

        self.step_count += 1
        self.time_s = float(self.step_count) * dt_s
        logger.debug(
            "Step %d (%.2f s): active=%d, exited=%d, pending=%d",
            self.step_count,
            self.time_s,
            self.n_vehicles,
            exited_count,
            self.pending_spawns,
        )
        return list(self.vehicles)
