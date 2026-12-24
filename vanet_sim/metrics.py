"""Per-step simulation metrics accumulator and CSV writers.

Writes per-timestep network connectivity rows to ``metrics.csv`` and completed
link lifecycle rows to ``links.csv`` strictly inside a configured output
directory ``out_dir``.
"""

from __future__ import annotations

import csv
import logging
from pathlib import Path
from typing import Any, Mapping, Sequence, TextIO

from vanet_sim import config
from vanet_sim.topology import CompletedLink

logger = logging.getLogger(__name__)

_REQUIRED_UPDATE_KEYS: tuple[str, ...] = (
    "active_links",
    "mean_degree",
    "link_breaks",
    "mean_link_duration_s",
    "n_vehicles",
)


def _resolve_contained_path(out_dir: str | Path, filename: str | Path) -> Path:
    """Resolve ``out_dir / filename`` and verify it stays inside ``out_dir``.

    Parameters
    ----------
    out_dir : str or Path
        Authorized output directory root.
    filename : str or Path
        Target relative file path inside ``out_dir``.

    Returns
    -------
    Path
        Validated target path contained within ``out_dir``.
    """
    resolved_dir = Path(out_dir).resolve()
    candidate_path = Path(filename)
    if candidate_path.is_absolute():
        resolved_target = candidate_path.resolve()
    else:
        resolved_target = (resolved_dir / candidate_path).resolve()

    if resolved_target != resolved_dir and resolved_dir not in resolved_target.parents:
        raise ValueError(
            f"Refusing I/O outside configured out_dir {str(resolved_dir)!r}: "
            f"target {str(resolved_target)!r}."
        )
    return resolved_target


def write_metrics_header(csv_writer: Any) -> None:
    """Write the 8-column ``metrics.csv`` header row once.

    Columns: ``step, time_s, density_level, active_links, mean_degree,
    link_breaks, mean_link_duration_s, n_vehicles`` (where ``time_s`` and
    ``mean_link_duration_s`` are in seconds, s).

    Parameters
    ----------
    csv_writer : csv.writer-compatible object
        CSV writer exposing ``writerow(sequence)``.
    """
    csv_writer.writerow(config.METRICS_CSV_COLUMNS)


# Convention: mean_link_duration_s reports the closed-only cumulative mean up to each step; end-of-run right-censored flush rows go only to links.csv.
def write_metrics_row(
    csv_writer: Any,
    step: int,
    time_s: float,
    density_level: str,
    update_result: Mapping[str, int | float],
) -> list[int | float | str]:
    """Write one per-step metrics row to ``metrics.csv`` in exact contract order.

    Parameters
    ----------
    csv_writer : csv.writer-compatible object
        CSV writer exposing ``writerow(sequence)``.
    step : int
        Discrete simulation step index (dimensionless integer).
    time_s : float
        Simulated elapsed time ``step * DT_S`` in seconds (s, >= 0).
    density_level : str
        Traffic density label (e.g., ``"low"``, ``"medium"``, ``"high"``).
    update_result : Mapping[str, int | float]
        Per-step dictionary returned by ``TopologyManager.update(step)``
        containing ``active_links`` (count), ``mean_degree`` (links/node),
        ``link_breaks`` (count), ``mean_link_duration_s`` (closed-only
        cumulative mean duration in seconds, s), and ``n_vehicles`` (count).

    Returns
    -------
    list[int | float | str]
        The 8-element row written to ``csv_writer``.
    """
    if time_s < 0.0:
        raise ValueError(f"time_s must be >= 0.0 s, got {time_s!r}.")
    if not density_level:
        raise ValueError("density_level must be a non-empty string.")
    missing_keys = [key for key in _REQUIRED_UPDATE_KEYS if key not in update_result]
    if missing_keys:
        raise KeyError(f"update_result missing required keys: {missing_keys}.")

    row: list[int | float | str] = [
        int(step),
        float(time_s),
        str(density_level),
        int(update_result["active_links"]),
        float(update_result["mean_degree"]),
        int(update_result["link_breaks"]),
        float(update_result["mean_link_duration_s"]),
        int(update_result["n_vehicles"]),
    ]
    csv_writer.writerow(row)
    return row


def write_links_csv(
    out_dir: str | Path,
    completed_links: Sequence[CompletedLink],
    filename: str = config.LINKS_CSV_FILENAME,
) -> Path:
    """Write ``links.csv`` inside ``out_dir`` from completed link records.

    Columns have units ``duration_s`` in seconds (s) and ``mean_rx_dbm`` in dBm.

    Parameters
    ----------
    out_dir : str or Path
        Output directory inside which ``links.csv`` is written.
    completed_links : Sequence[CompletedLink]
        Closed and end-of-run flushed ``CompletedLink`` records.
    filename : str, optional
        Target CSV filename inside ``out_dir`` (defaults to ``"links.csv"``).

    Returns
    -------
    Path
        Path to the written ``links.csv`` file.
    """
    target_path = _resolve_contained_path(out_dir=out_dir, filename=filename)
    target_path.parent.mkdir(parents=True, exist_ok=True)
    with target_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(config.LINKS_CSV_COLUMNS)
        for link_rec in completed_links:
            writer.writerow(link_rec.to_csv_row())
    return target_path


class MetricsWriter:
    """Context-managed per-step ``metrics.csv`` writer confined to ``out_dir``.

    Writes the header row once on open and appends one row per simulation step
    via ``write_metrics_row``.

    Parameters
    ----------
    out_dir : str or Path, optional
        Output directory root (all file I/O is restricted to ``out_dir``).
    filename : str, optional
        Relative CSV filename within ``out_dir`` (defaults to ``"metrics.csv"``).
    """

    def __init__(
        self,
        out_dir: str | Path = config.DEFAULT_OUT_DIR,
        filename: str = config.METRICS_CSV_FILENAME,
    ) -> None:
        self.out_dir: Path = Path(out_dir).resolve()
        self.csv_path: Path = _resolve_contained_path(
            out_dir=self.out_dir, filename=filename
        )
        self._handle: TextIO | None = None
        self._writer: Any | None = None
        self.rows: list[dict[str, int | float | str]] = []

    def open(self) -> MetricsWriter:
        """Open ``metrics.csv`` inside ``out_dir`` and write the header once.

        Returns
        -------
        MetricsWriter
            ``self`` for fluent / context-manager usage.
        """
        if self._handle is not None:
            return self
        self.csv_path.parent.mkdir(parents=True, exist_ok=True)
        self._handle = self.csv_path.open("w", newline="", encoding="utf-8")
        self._writer = csv.writer(self._handle)
        write_metrics_header(self._writer)
        return self

    def record_step(
        self,
        step: int,
        time_s: float,
        density_level: str,
        update_result: Mapping[str, int | float],
    ) -> dict[str, int | float | str]:
        """Append one step row to ``metrics.csv`` and store it in ``self.rows``.

        Parameters
        ----------
        step : int
            Simulation timestep index.
        time_s : float
            Elapsed simulation time in seconds (s).
        density_level : str
            CLI density regime string (``"low"``, ``"medium"``, ``"high"``).
        update_result : Mapping[str, int | float]
            Per-step metrics dictionary from ``TopologyManager.update(step)``
            where ``mean_link_duration_s`` (s) is the closed-only cumulative mean.

        Returns
        -------
        dict[str, int | float | str]
            Recorded row keyed by ``config.METRICS_CSV_COLUMNS``.
        """
        if self._writer is None:
            raise RuntimeError("MetricsWriter must be opened before calling record_step().")

        written_values = write_metrics_row(
            csv_writer=self._writer,
            step=step,
            time_s=time_s,
            density_level=density_level,
            update_result=update_result,
        )
        record_dict = dict(zip(config.METRICS_CSV_COLUMNS, written_values))
        self.rows.append(record_dict)
        return record_dict

    def close(self) -> None:
        """Flush and close the underlying ``metrics.csv`` file handle."""
        if self._handle is not None:
            self._handle.flush()
            self._handle.close()
            self._handle = None
            self._writer = None

    def __enter__(self) -> MetricsWriter:
        """Enter context manager, opening ``metrics.csv`` and writing header."""
        return self.open()

    def __exit__(
        self,
        exc_type: object,
        exc_val: object,
        exc_tb: object,
    ) -> None:
        """Exit context manager, ensuring ``metrics.csv`` is flushed and closed."""
        self.close()
