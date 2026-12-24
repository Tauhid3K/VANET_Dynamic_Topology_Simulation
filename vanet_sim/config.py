"""Single source of truth for all VANET Dynamic Topology Simulator parameters.

Every parameter uses explicit metric / RF unit suffixes (_m, _s, _mps, _mps2,
_ghz, _db, _dbm) where dimensional, and carries a one-line rationale comment
formatted as a Markdown table row ready to paste directly into DEFENSE.md.
"""

# ---------------------------------------------------------------------------
# Radio & Channel Parameters (5.9 GHz V2X Sidelink)
# ---------------------------------------------------------------------------

# | `CARRIER_FREQ_GHZ` | 5.9 GHz | Dedicated ITS / C-V2X PC5 sidelink carrier frequency (IEEE 802.11p / 3GPP TR 37.885). |
CARRIER_FREQ_GHZ: float = 5.9

# | `TX_POWER_DBM` | 23.0 dBm | Standard 200 mW V2X onboard-unit transmit power (3GPP TR 37.885 Class C OBU). |
TX_POWER_DBM: float = 23.0

# | `RX_SENSITIVITY_DBM` | -90.0 dBm | Minimum received power threshold for reliable V2X basic safety message decoding (113 dB link budget). |
RX_SENSITIVITY_DBM: float = -90.0

# | `D_MIN_M` | 1.0 m | Far-field reference distance clamp preventing log10 singularity as separation approaches zero. |
D_MIN_M: float = 1.0

# | `N_LOS` | 2.0 | Free-space inverse-square path-loss exponent for unobstructed line-of-sight V2V links. |
N_LOS: float = 2.0

# | `N_NLOS` | 2.5 | Elevated non-line-of-sight path-loss exponent (> N_LOS, in 2.5-3.0 range) capturing multi-vehicle scattering and diffraction. |
N_NLOS: float = 2.5

# | `C_LOS_DB` | 40.8 dB | LOS intercept (32.45 dB 1 m FSPL reference + 8.35 dB near-ground V2V antenna/feeder margin), giving PL_LOS(100 m) = 96.22 dB and d_max_LOS = 690.5 m. |
C_LOS_DB: float = 40.8

# | `C_NLOS_DB` | 43.0 dB | Constraint: Delta_100m <= 12.5 dB under d_max_LOS <= 700 m, d_max_NLOS >= 150 m, N_NLOS >= 2.5; we set C_NLOS_DB = 43.0 dB (> C_LOS_DB), giving Delta_100m = 12.2 dB at 100 m (+13.7 to +16.1 dB across 200-600 m) and d_max_NLOS = 152.5 m, which satisfies the constraint. |
C_NLOS_DB: float = 43.0

# | `SIGMA_DB` | 2.0 dB | Log-normal shadowing standard deviation (4.5*SIGMA_DB = 9.0 dB < 12.2 dB LOS-NLOS gap at 100 m, preventing unrealistic gap bridging; Karedal et al., 2011). |
SIGMA_DB: float = 2.0

# Deterministic link-horizon arithmetic at 113.0 dB budget (23.0 dBm Tx - (-90.0 dBm Rx)), 20*log10(5.9) = 15.41704 dB:
#   LOS:  20*log10(d_max_LOS)  = 113.0 - 15.41704 - 40.8 = 56.78296 -> log10(d_max_LOS)  = 2.839148 -> d_max_LOS  = 690.47 m
#   NLOS: 25*log10(d_max_NLOS) = 113.0 - 15.41704 - 43.0 = 54.58296 -> log10(d_max_NLOS) = 2.183318 -> d_max_NLOS = 152.52 m

# | `ZERO_SHADOWING_DB` | 0.0 dB | Deterministic shadowing offset used when no RNG is supplied (mean path-loss evaluation). |
ZERO_SHADOWING_DB: float = 0.0

# | `PATH_LOSS_DECADE_FACTOR_DB` | 10.0 dB | Standard logarithmic power conversion factor multiplying path-loss exponent n in 10*n*log10(d). |
PATH_LOSS_DECADE_FACTOR_DB: float = 10.0

# | `FREQ_LOSS_DECADE_FACTOR_DB` | 20.0 dB | Friis frequency-dependence coefficient in 20*log10(f_GHz). |
FREQ_LOSS_DECADE_FACTOR_DB: float = 20.0

# | `MAX_RANGE_M` | 1500.0 m | Outer evaluation horizon (2.17x d_max_LOS = 690.5 m, +809.5 m margin; PL_LOS(1500 m) = 119.74 dB is 3.37*SIGMA_DB below RX_SENSITIVITY_DBM), so path loss decides link survival. |
MAX_RANGE_M: float = 1500.0

# | `LOCAL_DENSITY_RADIUS_M` | 100.0 m | Half-width of the +/-100 m longitudinal sensing window around a link midpoint used to measure local linear traffic density. |
LOCAL_DENSITY_RADIUS_M: float = 100.0

# | `LOS_DECAY_URBAN_M` | 35.0 m | Exponential LOS blockage cross-section length in urban clutter (steeper LOS decay with local vehicle density). |
LOS_DECAY_URBAN_M: float = 35.0

# | `LOS_DECAY_HIGHWAY_M` | 15.0 m | Exponential LOS blockage cross-section length on open highway (< LOS_DECAY_URBAN_M due to wider sightlines and lack of street-canyon reflections). |
LOS_DECAY_HIGHWAY_M: float = 15.0

# | `LOS_DECAY_MULTIPLIER` | 1.0 | Neutral scale on the environment LOS decay constant; 1.0 reproduces the calibrated model exactly. Only the p_los sensitivity sweep uses other values. |
LOS_DECAY_MULTIPLIER: float = 1.0

# | `LINK_NLOS_PERSISTENCE_K` | 1 | Consecutive NLOS draws a soft-decision receiver holds before link close (k=1 hard-decision baseline; k>1 holds up to k-1 NLOS draws while inside d_max_LOS). |
LINK_NLOS_PERSISTENCE_K: int = 1
"""Consecutive NLOS draws a soft-decision receiver holds before link
close. k=1 reproduces hard-decision behavior (any NLOS closes the link).
k>1 models receiver robustness: a link survives up to k-1 consecutive
NLOS draws while still in LOS range. Default 1 preserves backward
compatibility; figures default to k sweep {1,2,3,5,10} at high density."""

STATE_LOS: str = "LOS"
STATE_NLOS: str = "NLOS"
VALID_CHANNEL_STATES: tuple[str, ...] = (STATE_LOS, STATE_NLOS)

ENV_URBAN: str = "urban"
ENV_HIGHWAY: str = "highway"
ENV_ALL: str = "all"
DEFAULT_ENVIRONMENT: str = ENV_URBAN
VALID_ENVIRONMENTS: tuple[str, ...] = (ENV_URBAN, ENV_HIGHWAY)
VALID_CLI_ENVIRONMENTS: tuple[str, ...] = (ENV_URBAN, ENV_HIGHWAY, ENV_ALL)

LOS_DECAY_BY_ENV_M: dict[str, float] = {
    ENV_URBAN: LOS_DECAY_URBAN_M,
    ENV_HIGHWAY: LOS_DECAY_HIGHWAY_M,
}

# ---------------------------------------------------------------------------
# Road Geometry & IDM Car-Following Mobility Parameters
# ---------------------------------------------------------------------------

# | `ROAD_LENGTH_M` | 3000.0 m | Straight 3 km highway segment providing room for platoon formation while keeping the 500/150/100 m per-lane spacings inside the 153–690 m LOS/NLOS transition band. |
ROAD_LENGTH_M: float = 3000.0

# | `ROAD_ORIGIN_M` | 0.0 m | Longitudinal coordinate where newly spawned vehicles enter the highway segment. |
ROAD_ORIGIN_M: float = 0.0

# | `NUM_LANES` | 2 | Parallel unidirectional lanes permitting cross-lane overtaking without lane-change confounding. |
NUM_LANES: int = 2

# | `LANE_WIDTH_M` | 3.5 m | Standard highway lane width separating parallel lane centerlines laterally. |
LANE_WIDTH_M: float = 3.5

# | `VEHICLE_LENGTH_M` | 4.5 m | Typical passenger-vehicle length subtracted from center-to-center spacing for IDM net bumper gap (Treiber et al., 2000). |
VEHICLE_LENGTH_M: float = 4.5

# | `IDM_DESIRED_SPEED_MPS` | 28.0 m/s | Mean free-flow desired speed (~100.8 km/h) for highway traffic (Treiber et al., 2000). |
IDM_DESIRED_SPEED_MPS: float = 28.0

# | `IDM_SPEED_SPREAD_MPS` | 4.0 m/s | Half-width of uniform per-vehicle desired-speed heterogeneity driving relative motion and link churn. |
IDM_SPEED_SPREAD_MPS: float = 4.0

# | `IDM_MIN_DESIRED_SPEED_MPS` | 15.0 m/s | Lower bound on sampled desired speed preventing unrealistic creeping vehicles in free flow. |
IDM_MIN_DESIRED_SPEED_MPS: float = 15.0

# | `IDM_TIME_HEADWAY_S` | 1.5 s | Safe desired time headway T in IDM car-following (Treiber et al., 2000). |
IDM_TIME_HEADWAY_S: float = 1.5

# | `IDM_MIN_GAP_M` | 2.0 m | Minimum standstill bumper-to-bumper jam distance s0 in IDM (Treiber et al., 2000). |
IDM_MIN_GAP_M: float = 2.0

# | `IDM_MAX_ACCEL_MPS2` | 1.4 m/s^2 | Maximum comfortable forward acceleration a in IDM (Treiber et al., 2000). |
IDM_MAX_ACCEL_MPS2: float = 1.4

# | `IDM_COMFORT_DECEL_MPS2` | 2.0 m/s^2 | Comfortable braking deceleration b governing IDM intelligent approaching term (Treiber et al., 2000). |
IDM_COMFORT_DECEL_MPS2: float = 2.0

# | `IDM_ACCEL_EXPONENT` | 4.0 | Standard free-road smooth acceleration exponent delta in IDM (Treiber et al., 2000). |
IDM_ACCEL_EXPONENT: float = 4.0

# | `MIN_SPEED_MPS` | 0.0 m/s | Non-negativity clamp on longitudinal speed preventing reverse travel during hard braking. |
MIN_SPEED_MPS: float = 0.0

# | `SPAWN_MIN_HEADWAY_M` | 15.0 m | Minimum clear entrance bumper distance at x_m = 0 required to release a queued respawn safely. |
SPAWN_MIN_HEADWAY_M: float = 15.0

# | `LEADER_FALLBACK_GAP_M` | 1000000.0 m | Effectively infinite longitudinal gap assigned to the front-most vehicle in each lane (free-road regime). |
LEADER_FALLBACK_GAP_M: float = 1.0e6

# | `DEBUG_CONSTANT_SPEED_MPS` | 25.0 m/s | Constant longitudinal velocity used exclusively in `--mode debug` kinematic verification. |
DEBUG_CONSTANT_SPEED_MPS: float = 25.0

MODE_IDM: str = "idm"
MODE_DEBUG: str = "debug"
DEFAULT_MODE: str = MODE_IDM
VALID_MODES: tuple[str, ...] = (MODE_IDM, MODE_DEBUG)

# ---------------------------------------------------------------------------
# Simulation Timing & Traffic Density Regimes
# ---------------------------------------------------------------------------

# | `DT_S` | 0.25 s | Discrete simulation timestep (4 Hz); 600 steps span 150 s (>100 s stationary validation horizon) with stable IDM Euler updates. |
DT_S: float = 0.25

# | `DEFAULT_STEPS` | 600 | Reference simulation length (150 s simulated time) balancing steady-state statistics and <30 s CPU runtime. |
DEFAULT_STEPS: int = 600

# | `DEFAULT_SEED` | 42 | Default deterministic seed initializing explicit numpy.random.Generator instances. |
DEFAULT_SEED: int = 42

DENSITY_LOW: str = "low"
DENSITY_MEDIUM: str = "medium"
DENSITY_HIGH: str = "high"
DENSITY_ALL: str = "all"
DEFAULT_DENSITY: str = DENSITY_LOW
ORDERED_DENSITIES: tuple[str, ...] = (DENSITY_LOW, DENSITY_MEDIUM, DENSITY_HIGH)
VALID_CLI_DENSITIES: tuple[str, ...] = (
    DENSITY_LOW,
    DENSITY_MEDIUM,
    DENSITY_HIGH,
    DENSITY_ALL,
)

# Density levels defined by target per-lane inter-vehicle spacing so all three
# sit inside the LOS/NLOS transition band (153-690 m); a level outside this
# band would not exercise the p_los(density) mechanism that this project
# measures. Per-lane spacing is the quantity that determines IDM behavior and
# per-lane neighbor density. High at 100 m/lane stays below IDM jam capacity at
# highway speed (jam spacing ~45 m), so count-lock can hold; high at 50 m/lane
# was unphysical and saturated the lane.
# Formula: n_per_lane = round(ROAD_LENGTH_M / spacing_m_per_lane), total = n_per_lane * NUM_LANES
# Arithmetic (ROAD_LENGTH_M = 3000.0 m, NUM_LANES = 2):
#   low:    500.0 m/lane -> n_per_lane = round(3000.0 / 500.0) =  6 veh/lane -> total =  6 * 2 = 12 vehicles
#   medium: 150.0 m/lane -> n_per_lane = round(3000.0 / 150.0) = 20 veh/lane -> total = 20 * 2 = 40 vehicles
#   high:   100.0 m/lane -> n_per_lane = round(3000.0 / 100.0) = 30 veh/lane -> total = 30 * 2 = 60 vehicles [matches SKILL.md benchmark]

# | `DENSITY_SPACING_PER_LANE_M` | low=500 m, medium=150 m, high=100 m | Primary per-lane inter-vehicle spacings inside the 153-690 m LOS/NLOS band and below IDM ~45 m jam capacity. |
DENSITY_SPACING_PER_LANE_M: dict[str, float] = {
    DENSITY_LOW: 500.0,
    DENSITY_MEDIUM: 150.0,
    DENSITY_HIGH: 100.0,
}

# | `DENSITY_VEHICLE_COUNTS` | low=12, medium=40, high=60 | Derived active vehicle counts `round(ROAD_LENGTH_M / spacing_m_per_lane) * NUM_LANES` on the 3000 m, 2-lane highway. |
DENSITY_VEHICLE_COUNTS: dict[str, int] = {
    level: int(round(ROAD_LENGTH_M / spacing_m_per_lane)) * NUM_LANES
    for level, spacing_m_per_lane in DENSITY_SPACING_PER_LANE_M.items()
}

# ---------------------------------------------------------------------------
# Metrics Contract & Visualization Configuration
# ---------------------------------------------------------------------------

METRICS_CSV_COLUMNS: tuple[str, ...] = (
    "step",
    "time_s",
    "density_level",
    "active_links",
    "mean_degree",
    "link_breaks",
    "mean_link_duration_s",
    "n_vehicles",
)

LINKS_CSV_COLUMNS: tuple[str, ...] = (
    "link_id",
    "veh_a",
    "veh_b",
    "birth_step",
    "death_step",
    "duration_s",
    "mean_rx_dbm",
)

DEFAULT_OUT_DIR: str = "."
DEFAULT_CLI_OUT_DIR: str = "./output/"
METRICS_CSV_FILENAME: str = "metrics.csv"
LINKS_CSV_FILENAME: str = "links.csv"
BREAK_RATE_PLOT_FILENAME: str = "break_rate_vs_density.png"
DURATION_HIST_PLOT_FILENAME: str = "duration_histogram_low_vs_high.png"
DEGREE_TS_PLOT_FILENAME: str = "mean_degree_timeseries.png"
ENV_COMPARISON_PLOT_FILENAME: str = "environment_comparison.png"
DURATION_VS_K_PLOT_FILENAME: str = "duration_vs_k.png"
TOPOLOGY_GIF_FILENAME: str = "topology.gif"
TOPOLOGY_K_COMPARISON_GIF_FILENAME: str = "topology_k_comparison.gif"
P_LOS_SENSITIVITY_PLOT_FILENAME: str = "p_los_sensitivity.png"
P_LOS_SENSITIVITY_DURATION_PLOT_FILENAME: str = "p_los_sensitivity_duration.png"

PLOT_DPI: int = 150
PLOT_FIG_WIDTH: float = 8.0
PLOT_FIG_HEIGHT: float = 5.0
ANIM_FIG_WIDTH: float = 10.0
ANIM_FIG_HEIGHT: float = 3.5
HISTOGRAM_BINS: int = 20
ANIMATION_FPS: int = 4
ANIMATION_STRIDE_STEPS: int = 5
ANIMATION_MAX_FRAMES: int = 120

# | `ANIMATION_DURATION_S` | 60.0 s | Simulated time shown in topology.gif (60.0 s / DT_S 0.25 s = 240 steps; stride 5 -> 48 frames at 4 fps = 12 s). |
ANIMATION_DURATION_S: float = 60.0

# | `ANIMATION_DEFAULT_DENSITY` | high | Density animated by default; the densest level shows the most link churn. |
ANIMATION_DEFAULT_DENSITY: str = DENSITY_HIGH

# Presentation styling (figure layout and colors only; no physics)
BREAK_PLOT_FIG_HEIGHT: float = 7.0
DENSITY_COLORS: dict[str, str] = {
    DENSITY_LOW: "tab:blue",
    DENSITY_MEDIUM: "tab:green",
    DENSITY_HIGH: "tab:red",
}
ENV_COLORS: dict[str, str] = {
    ENV_URBAN: "tab:red",
    ENV_HIGHWAY: "tab:blue",
}
ENV_MARKERS: dict[str, str] = {
    ENV_URBAN: "o",
    ENV_HIGHWAY: "s",
}
LANE_COLORS: tuple[str, ...] = ("tab:blue", "tab:orange", "tab:purple", "tab:brown")
HISTOGRAM_ALPHA: float = 0.5
# Upper quantile of pooled closed-link durations that sets the histogram x-range (longer durations fold into the last bin).
HISTOGRAM_UPPER_QUANTILE: float = 0.99
# Degree time-series legend sits below the axes (axes-fraction anchor) so it never covers a trace.
TIMESERIES_LEGEND_ANCHOR: tuple[float, float] = (0.5, -0.15)
ANIM_DPI: int = 80
ANIM_DOT_SIZE: float = 18.0
ANIM_LINK_COLOR: str = "grey"
ANIM_LINK_LINEWIDTH: float = 0.4
ANIM_LINK_ALPHA: float = 0.5
# Link arcs rise above the lanes by this many lane-units per meter of separation, so same-lane links do not overlap the lane line.
ANIM_ARC_HEIGHT_PER_M: float = 0.004
ANIM_ARC_POINTS: int = 16
ANIM_Y_MARGIN: float = 0.5
# Vertical axis headroom covers arcs up to this separation; rarer longer (shadowing-assisted) links are clipped at the top edge.
ANIM_MAX_ARC_SPAN_M: float = 800.0
ANIM_SUBPLOT_ADJUST: dict[str, float] = {"left": 0.08, "right": 0.98, "bottom": 0.18, "top": 0.88}
SUBTITLE_Y_POS: float = 0.01
SUBTITLE_FONTSIZE: float = 8.5
SUBTITLE_COLOR: str = "dimgrey"
BREAK_PLOT_LAYOUT_RECT: tuple[float, float, float, float] = (0.0, 0.04, 1.0, 0.96)
SINGLE_PANEL_LAYOUT_RECT: tuple[float, float, float, float] = (0.0, 0.05, 1.0, 1.0)
TIMESERIES_LAYOUT_RECT: tuple[float, float, float, float] = (0.0, 0.06, 1.0, 1.0)
PERSISTENCE_K_SWEEP: tuple[int, ...] = (1, 2, 3, 5, 10)
MEASURED_V2X_MIN_DURATION_S: float = 1.0
MEASURED_V2X_MAX_DURATION_S: float = 5.0
MEASURED_V2X_BAND_COLOR: str = "tab:green"
MEASURED_V2X_BAND_ALPHA: float = 0.12
# p_los decay sensitivity sweep (reported model: k=5, urban, seed 42, 600-step IDM; multipliers scale LOS_DECAY_URBAN_M only for the sweep)
SENSITIVITY_DECAY_MULTIPLIERS: tuple[float, ...] = (0.5, 1.0, 1.5, 2.0)
SENSITIVITY_PERSISTENCE_K: int = 5
SENSITIVITY_MULTIPLIER_COLORS: tuple[str, ...] = ("tab:blue", "tab:green", "tab:orange", "tab:red")
SENSITIVITY_TITLE_WRAP_FONTSIZE: float = 11.0
# Values are listed in the legend (not on the points) because the lines nearly coincide at low density.
SENSITIVITY_LEGEND_LOC: str = "lower right"
K_COMP_ANIM_FIG_WIDTH: float = 12.5
K_COMP_ANIM_FIG_HEIGHT: float = 4.2
K_COMP_ANIM_SUBPLOT_ADJUST: dict[str, float] = {
    "left": 0.055,
    "right": 0.985,
    "bottom": 0.19,
    "top": 0.84,
    "wspace": 0.08,
}
K_COMP_PANEL_SPECS: tuple[tuple[str, int], ...] = (
    (DENSITY_LOW, 1),
    (DENSITY_HIGH, 1),
    (DENSITY_HIGH, 5),
)
# Multi-seed robustness study (60 runs: 10 seeds x 2 k values x 3 densities; defaults unchanged)
MULTI_SEED_SEEDS: tuple[int, ...] = (42, 1, 7, 13, 99, 2024, 314, 271, 161, 2718)
MULTI_SEED_K_VALUES: tuple[int, ...] = (1, 5)
MULTI_SEED_SUBDIR: str = "multi_seed"
MULTI_SEED_RESULTS_CSV_FILENAME: str = "multi_seed_results.csv"
MULTI_SEED_RESULTS_COLUMNS: tuple[str, ...] = (
    "k",
    "density",
    "metric",
    "mean",
    "std",
    "min",
    "max",
    "n_seeds",
)
MULTI_SEED_BREAKS_PLOT_FILENAME: str = "multi_seed_breaks.png"
MULTI_SEED_DEGREE_PLOT_FILENAME: str = "multi_seed_degree.png"
MULTI_SEED_DURATION_PLOT_FILENAME: str = "multi_seed_duration.png"
MULTI_SEED_K_COLORS: dict[int, str] = {
    1: "tab:blue",
    5: "tab:orange",
}
MULTI_SEED_BAR_WIDTH: float = 0.36
