"""
Physical constants and simulation parameters for the ACM.
All internal units: km, km/s, kg, seconds.
Reference: NSH 2026 Problem Statement, Section 3 & 5.
"""
import numpy as np

# === Earth Parameters ===
MU: float = 398600.4418            # km³/s² — Earth standard gravitational parameter
RE: float = 6378.137               # km — Earth equatorial radius (WGS84)
J2: float = 1.08263e-3             # dimensionless — J2 zonal harmonic
EARTH_ROT_RATE: float = 7.2921159e-5  # rad/s — Earth sidereal rotation rate

# === Spacecraft Parameters ===
DRY_MASS: float = 500.0            # kg
INIT_FUEL: float = 50.0            # kg
ISP: float = 300.0                 # s — specific impulse
G0: float = 9.80665e-3             # km/s² — standard gravity (NOTE: km/s² not m/s²)
G0_MS: float = 9.80665             # m/s² — for Tsiolkovsky (which needs m/s)
MAX_DV: float = 0.015              # km/s — max delta-v per burn (= 15 m/s)
COOLDOWN: float = 600.0            # s — mandatory thruster cooldown
SIGNAL_DELAY: float = 10.0         # s — command uplink latency

# === Conjunction Parameters ===
D_CRIT: float = 0.100              # km — collision threshold (100 m)
D_WARNING: float = 5.0             # km — warning threshold
D_SAFE_TARGET: float = 1.0         # km — target miss distance for maneuvers
CONJUNCTION_HORIZON: float = 86400.0  # s — predict 24 hours ahead
COARSE_DT: float = 60.0            # s — coarse propagation timestep for screening
FINE_DT: float = 1.0               # s — fine propagation for TCA refinement
KD_TREE_RADIUS: float = 50.0       # km — spatial query radius for KD-tree

# === Station-Keeping ===
SK_RADIUS: float = 10.0            # km — nominal orbital slot bounding sphere
FUEL_EOL_FRACTION: float = 0.05    # 5% — end-of-life fuel threshold
GRAVEYARD_ALTITUDE_DELTA: float = 25.0  # km — final orbit raise for EOL disposal

# === Propagation ===
DEFAULT_DT: float = 10.0           # s — default RK4 step size for satellites
BULK_DT: float = 30.0              # s — RK4 step size for bulk debris propagation

# === Telemetry History ===
MAX_EVENT_LOG: int = 120
MAX_HISTORY_POINTS: int = 240

# === Derived Constants ===
VE: float = ISP * G0               # km/s — effective exhaust velocity
