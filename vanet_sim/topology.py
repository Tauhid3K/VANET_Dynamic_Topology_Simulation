"""Dynamic V2V link topology manager and link lifecycle tracker.

Evaluates candidate vehicle pairs within ``MAX_RANGE_M`` at each discrete
timestep, measures local linear traffic density within
``+/-LOCAL_DENSITY_RADIUS_M`` around each pair's longitudinal midpoint across
all lanes, draws an independent per-link per-timestep LOS/NLOS state and
shadowing sample via an explicit ``numpy.random.Generator``, tracks link
births and deaths, and writes completed / right-censored link records to
``links.csv``.
"""

from __future__ import annotations

from bisect import bisect_left, bisect_right
import csv
from dataclasses import dataclass, field
import logging
import math
from pathlib import Path
from typing import Sequence

import numpy as np

from vanet_sim import channel, config
from vanet_sim.mobility import Road
from vanet_sim.vehicle import Vehicle

logger = logging.getLogger(__name__)

PairKey = tuple[int, int]


@dataclass
class OpenLink:
    """In-flight lifecycle state for a currently active undirected V2V link.

    Channel LOS/NLOS state is deliberately NOT stored here so propagation
    states can never be cached across timesteps.

    Attributes
    ----------
    birth_step : int
        Simulation step index at which the link most recently came up.
    birth_time_s : float
        Simulation timestamp at ``birth_step`` in seconds (s).
    rx_samples_dbm : list[float]
        Received signal power samples in dBm collected while the link is up.
    nlos_streak : int
        Consecutive NLOS draws while in LOS range since the last LOS draw
        or range exit. Resets to 0 on any LOS draw or on exit from LOS range.
        A link stays up while nlos_streak < LINK_NLOS_PERSISTENCE_K.
    """

    birth_step: int
    birth_time_s: float
    rx_samples_dbm: list[float] = field(default_factory=list)
    nlos_streak: int = 0


@dataclass(frozen=True)
class CompletedLink:
    """Closed or end-of-run flushed link record matching ``links.csv`` schema.

    Attributes
    ----------
    link_id : int
        Monotonically increasing integer link lifecycle identifier.
    veh_a : int
        Lower vehicle identifier of the undirected pair.
    veh_b : int
        Higher vehicle identifier of the undirected pair.
    birth_step : int
        Step index when the link came up.
    death_step : int
        Step index when the link went down (or ``final_step`` if right-censored).
    duration_s : float
        Link lifetime ``(death_step - birth_step) * dt_s`` in seconds (s).
    mean_rx_dbm : float
        Arithmetic mean received power across active steps in dBm.
    """

    link_id: int
    veh_a: int
    veh_b: int
    birth_step: int
    death_step: int
    duration_s: float
    mean_rx_dbm: float

    def to_csv_row(self) -> list[int | float]:
        """Serialize record fields in exact ``config.LINKS_CSV_COLUMNS`` order.

        Returns
        -------
        list[int | float]
            Row values ``[link_id, veh_a, veh_b, birth_step, death_step, duration_s, mean_rx_dbm]``.
        """
        return [
            self.link_id,
            self.veh_a,
            self.veh_b,
            self.birth_step,
            self.death_step,
            self.duration_s,
            self.mean_rx_dbm,
        ]


def compute_midpoint_local_density_veh_per_m(
    sorted_x_m: Sequence[float],
    x_a_m: float,
    x_b_m: float,
    radius_m: float = config.LOCAL_DENSITY_RADIUS_M,
) -> float:
    """Compute local linear vehicle density (veh/m) around a pair's midpoint.

    Counts all vehicles across all lanes with longitudinal position inside
    ``[midpoint_x_m - radius_m, midpoint_x_m + radius_m]`` where
    ``midpoint_x_m = 0.5 * (x_a_m + x_b_m)``, divided by ``2 * radius_m``.

    Parameters
    ----------
    sorted_x_m : Sequence[float]
        Ascending-sorted longitudinal vehicle coordinates ``x_m`` in meters (m)
        across all lanes.
    x_a_m : float
        Longitudinal coordinate of vehicle A in meters (m).
    x_b_m : float
        Longitudinal coordinate of vehicle B in meters (m).
    radius_m : float, optional
        Half-width of longitudinal sensing window in meters (m, > 0).

    Returns
    -------
    float
        Local linear density in vehicles per meter (veh/m).
    """
    if radius_m <= 0.0:
        raise ValueError(f"radius_m must be > 0.0 m, got {radius_m!r}.")

    midpoint_x_m = 0.5 * (x_a_m + x_b_m)
    lower_x_m = midpoint_x_m - radius_m
    upper_x_m = midpoint_x_m + radius_m
    left_idx = bisect_left(sorted_x_m, lower_x_m)
    right_idx = bisect_right(sorted_x_m, upper_x_m)
    vehicles_in_window = right_idx - left_idx
    window_width_m = 2.0 * radius_m
    return float(vehicles_in_window) / window_width_m


class TopologyManager:
    """Per-timestep V2V link evaluator and lifecycle manager.

    Parameters
    ----------
    rng : numpy.random.Generator
        Explicit seeded random generator used for all LOS/NLOS Bernoulli draws
        and path-loss shadowing draws.
    environment : str, optional
        Propagation environment key (``"urban"`` or ``"highway"``).
    road : Road or None, optional
        Optional ``Road`` instance from which ``update(step)`` reads active
        vehicles when ``vehicles`` is not passed directly.
    links_csv_path : str or Path or None, optional
        If provided, initializes ``links.csv`` with header and streams closed
        and end-of-run flushed link rows directly to disk.
    max_range_m : float, optional
        Maximum Euclidean pair evaluation horizon in meters (m).
    local_density_radius_m : float, optional
        Half-width of pair-midpoint local density window in meters (m).
    rx_sensitivity_dbm : float, optional
        Minimum received power threshold for an active link in dBm.
    dt_s : float, optional
        Simulation timestep duration in seconds (s).
    """

    def __init__(
        self,
        rng: np.random.Generator,
        environment: str = config.DEFAULT_ENVIRONMENT,
        road: Road | None = None,
        links_csv_path: str | Path | None = None,
        max_range_m: float = config.MAX_RANGE_M,
        local_density_radius_m: float = config.LOCAL_DENSITY_RADIUS_M,
        rx_sensitivity_dbm: float = config.RX_SENSITIVITY_DBM,
        dt_s: float = config.DT_S,
        link_nlos_persistence_k: int = config.LINK_NLOS_PERSISTENCE_K,
        los_decay_multiplier: float = config.LOS_DECAY_MULTIPLIER,
    ) -> None:
        if not isinstance(rng, np.random.Generator):
            raise TypeError("rng must be an explicit numpy.random.Generator instance.")
        if environment not in config.VALID_ENVIRONMENTS:
            raise ValueError(
                f"Unsupported environment {environment!r}; expected one of "
                f"{config.VALID_ENVIRONMENTS}."
            )
        if max_range_m <= 0.0:
            raise ValueError(f"max_range_m must be > 0.0 m, got {max_range_m!r}.")
        if local_density_radius_m <= 0.0:
            raise ValueError(
                f"local_density_radius_m must be > 0.0 m, got {local_density_radius_m!r}."
            )
        if dt_s <= 0.0:
            raise ValueError(f"dt_s must be > 0.0 s, got {dt_s!r}.")
        if link_nlos_persistence_k < 1:
            raise ValueError(
                f"link_nlos_persistence_k must be >= 1, got {link_nlos_persistence_k!r}."
            )

        self.rng: np.random.Generator = rng
        self.environment: str = environment
        self.road: Road | None = road
        self.max_range_m: float = float(max_range_m)
        self.local_density_radius_m: float = float(local_density_radius_m)
        self.rx_sensitivity_dbm: float = float(rx_sensitivity_dbm)
        self.dt_s: float = float(dt_s)
        if los_decay_multiplier <= 0.0:
            raise ValueError(
                f"los_decay_multiplier must be > 0, got {los_decay_multiplier!r}."
            )
        self.link_nlos_persistence_k: int = int(link_nlos_persistence_k)
        self.los_decay_multiplier: float = float(los_decay_multiplier)
        self.d_max_los_m: float = float(
            10.0
            ** (
                (
                    config.TX_POWER_DBM
                    - self.rx_sensitivity_dbm
                    - config.FREQ_LOSS_DECADE_FACTOR_DB
                    * math.log10(config.CARRIER_FREQ_GHZ)
                    - config.C_LOS_DB
                )
                / (config.PATH_LOSS_DECADE_FACTOR_DB * config.N_LOS)
            )
        )

        self.active_links: dict[PairKey, OpenLink] = {}
        self.closed_links: list[CompletedLink] = []
        self._next_link_id: int = 0
        self._closed_count: int = 0
        self._closed_duration_sum_s: float = 0.0

        self.links_csv_path: Path | None = (
            Path(links_csv_path) if links_csv_path is not None else None
        )
        if self.links_csv_path is not None:
            self._init_links_csv(self.links_csv_path)

    def _init_links_csv(self, csv_path: Path) -> None:
        """Create ``links.csv`` with the exact ``LINKS_CSV_COLUMNS`` header."""
        csv_path.parent.mkdir(parents=True, exist_ok=True)
        with csv_path.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.writer(handle)
            writer.writerow(config.LINKS_CSV_COLUMNS)

    def _append_links_csv_rows(self, records: Sequence[CompletedLink]) -> None:
        """Append completed link records to ``self.links_csv_path`` if configured."""
        if self.links_csv_path is None or not records:
            return
        with self.links_csv_path.open("a", newline="", encoding="utf-8") as handle:
            writer = csv.writer(handle)
            for rec in records:
                writer.writerow(rec.to_csv_row())

    def _close_pair(self, pair_key: PairKey, death_step: int) -> CompletedLink:
        """Close an open pair at ``death_step`` and compute its summary statistics."""
        open_link = self.active_links.pop(pair_key)
        duration_s = float(death_step - open_link.birth_step) * self.dt_s
        mean_rx_dbm = float(np.mean(open_link.rx_samples_dbm))
        completed = CompletedLink(
            link_id=self._next_link_id,
            veh_a=pair_key[0],
            veh_b=pair_key[1],
            birth_step=open_link.birth_step,
            death_step=death_step,
            duration_s=duration_s,
            mean_rx_dbm=mean_rx_dbm,
        )
        self._next_link_id += 1
        self.closed_links.append(completed)
        self._closed_count += 1
        self._closed_duration_sum_s += duration_s
        return completed

    @property
    def cumulative_mean_link_duration_s(self) -> float:
        """Return cumulative mean duration (s) over all links closed so far (0.0 if none)."""
        if self._closed_count == 0:
            return 0.0
        return float(self._closed_duration_sum_s / float(self._closed_count))

    def update(
        self,
        step: int,
        vehicles: Sequence[Vehicle] | None = None,
    ) -> dict[str, int | float]:
        """Evaluate all vehicle pairs within ``MAX_RANGE_M`` at timestep ``step``.

        Draws an independent LOS/NLOS Bernoulli outcome and Gaussian shadowing
        sample for every candidate pair at every step, updates open/closed link
        lifecycles, and returns per-step topology metrics.

        Parameters
        ----------
        step : int
            Current discrete simulation timestep index.
        vehicles : Sequence[Vehicle] or None, optional
            Active vehicles on the road; if ``None``, reads ``self.road.vehicles``.

        Returns
        -------
        dict[str, int | float]
            Step metrics dictionary with keys ``active_links``, ``mean_degree``,
            ``link_breaks``, ``mean_link_duration_s`` (cumulative mean over
            links closed up to ``step``), and ``n_vehicles``.
        """
        if vehicles is None:
            if self.road is None:
                raise ValueError(
                    "vehicles must be provided when TopologyManager has no attached Road."
                )
            current_vehicles = list(self.road.vehicles)
        else:
            current_vehicles = list(vehicles)

        # Canonical ordering by veh_id guarantees deterministic RNG consumption
        current_vehicles.sort(key=lambda veh: veh.veh_id)
        n_vehicles = len(current_vehicles)
        sorted_x_m = sorted(veh.x_m for veh in current_vehicles)
        current_time_s = float(step) * self.dt_s

        up_pairs_this_step: set[PairKey] = set()

        for idx_a in range(n_vehicles):
            veh_a = current_vehicles[idx_a]
            for idx_b in range(idx_a + 1, n_vehicles):
                veh_b = current_vehicles[idx_b]
                distance_m = veh_a.distance_to_m(veh_b)
                if distance_m > self.max_range_m:
                    continue

                local_density_veh_per_m = compute_midpoint_local_density_veh_per_m(
                    sorted_x_m=sorted_x_m,
                    x_a_m=veh_a.x_m,
                    x_b_m=veh_b.x_m,
                    radius_m=self.local_density_radius_m,
                )
                prob_los = channel.p_los(
                    density_veh_per_m=local_density_veh_per_m,
                    environment=self.environment,
                    decay_multiplier=self.los_decay_multiplier,
                )
                u_draw = float(self.rng.random())
                state = config.STATE_LOS if u_draw < prob_los else config.STATE_NLOS

                rx_dbm = channel.rx_power_dbm(
                    distance_m=distance_m,
                    state=state,
                    environment=self.environment,
                    rng=self.rng,
                )

                pair_key: PairKey = (
                    min(veh_a.veh_id, veh_b.veh_id),
                    max(veh_a.veh_id, veh_b.veh_id),
                )
                in_los_range = distance_m <= self.d_max_los_m
                existing = self.active_links.get(pair_key)

                # Streak bookkeeping
                if state == config.STATE_LOS:
                    new_streak = 0
                elif in_los_range:
                    new_streak = (existing.nlos_streak + 1) if existing is not None else 1
                else:
                    new_streak = 0  # out of range -> real break, reset

                # Link-up decision with NLOS persistence
                has_signal = rx_dbm >= self.rx_sensitivity_dbm
                survives_via_persistence = (
                    state == config.STATE_NLOS
                    and in_los_range
                    and existing is not None
                    and new_streak < self.link_nlos_persistence_k
                )
                link_is_up = has_signal or survives_via_persistence

                if link_is_up:
                    up_pairs_this_step.add(pair_key)
                    if existing is None:
                        existing = OpenLink(
                            birth_step=step,
                            birth_time_s=current_time_s,
                        )
                        self.active_links[pair_key] = existing
                    existing.nlos_streak = new_streak
                    if has_signal:
                        existing.rx_samples_dbm.append(rx_dbm)
                    # If not has_signal, the link is alive but degraded: no rx sample appended.

        # Close pairs that were active on the previous step but are down now
        broken_keys = sorted(
            pair_key
            for pair_key in self.active_links
            if pair_key not in up_pairs_this_step
        )
        newly_closed: list[CompletedLink] = [
            self._close_pair(pair_key, death_step=step) for pair_key in broken_keys
        ]
        self._append_links_csv_rows(newly_closed)

        active_link_count = len(self.active_links)
        mean_degree = (
            (2.0 * float(active_link_count) / float(n_vehicles))
            if n_vehicles > 0
            else 0.0
        )
        link_breaks = len(newly_closed)
        mean_link_duration_s = self.cumulative_mean_link_duration_s

        logger.debug(
            "Step %d: n_veh=%d, active_links=%d, mean_deg=%.2f, breaks=%d",
            step,
            n_vehicles,
            active_link_count,
            mean_degree,
            link_breaks,
        )

        return {
            "active_links": active_link_count,
            "mean_degree": mean_degree,
            "link_breaks": link_breaks,
            "mean_link_duration_s": mean_link_duration_s,
            "n_vehicles": n_vehicles,
        }

    def flush(self, final_step: int) -> list[CompletedLink]:
        """Right-censor and flush all remaining open links at ``final_step``.

        Parameters
        ----------
        final_step : int
            Final simulation step index recorded as ``death_step`` for
            still-active links.

        Returns
        -------
        list[CompletedLink]
            List of flushed right-censored link records.
        """
        remaining_keys = sorted(self.active_links.keys())
        flushed: list[CompletedLink] = [
            self._close_pair(pair_key, death_step=final_step)
            for pair_key in remaining_keys
        ]
        self._append_links_csv_rows(flushed)
        return flushed
