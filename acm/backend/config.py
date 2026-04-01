"""
Physical constants and simulation parameters for the ACM.
All internal units: km, km/s, kg, seconds.
Reference: NSH 2026 Problem Statement, Section 3 and 5.
"""

# Earth parameters
MU: float = 398600.4418
RE: float = 6378.137
J2: float = 1.08263e-3
EARTH_ROT_RATE: float = 7.2921159e-5

# Spacecraft parameters
DRY_MASS: float = 500.0
INIT_FUEL: float = 50.0
ISP: float = 300.0
G0: float = 9.80665e-3
G0_MS: float = 9.80665
MAX_DV: float = 0.015
COOLDOWN: float = 600.0
SIGNAL_DELAY: float = 10.0

# Conjunction parameters
D_CRIT: float = 0.100
D_WARNING: float = 5.0
D_SAFE_TARGET: float = 1.0
CONJUNCTION_HORIZON: float = 86400.0
LIVE_CONJUNCTION_HORIZON: float = 21600.0
COARSE_DT: float = 60.0
FINE_DT: float = 1.0
KD_TREE_RADIUS: float = 50.0

# Station-keeping
SK_RADIUS: float = 10.0
FUEL_EOL_FRACTION: float = 0.05
GRAVEYARD_ALTITUDE_DELTA: float = 25.0

# Propagation
DEFAULT_DT: float = 10.0
BULK_DT: float = 30.0

# Telemetry history
MAX_EVENT_LOG: int = 120
MAX_HISTORY_POINTS: int = 240

# Derived constants
VE: float = ISP * G0
