# ACM Backend Developer Guide
## Quick Reference for NSH 2026 Implementation

> Update 2026-03-28: The current system includes deterministic demo presets, propagated nominal-slot recovery logic, benchmark mode, richer mission-control snapshots, and a backend-served judge path on `:8000`.

> **TL;DR**: The ACM backend is a verified orbital mechanics system for autonomous satellite debris avoidance. Use this guide to understand the architecture and find the right module for your task.

---

## Using the Custom Agent

### Invoke the ACM Backend Verifier Agent When:

```
@acm-backend-verifier analyze [component] for NSH 2026 compliance
@acm-backend-verifier verify [equations|algorithms|implementation] in [file]
@acm-backend-verifier check [requirements|constraints|safety] for [feature]
```

**Examples**:
- "Verify the conjunction detection algorithm is correct"
- "Check if the fuel calculations use Tsiolkovsky equation properly"
- "Review the evasion burn logic and ensure it uses CW equations"
- "Validate that all NSH 2026 thresholds are implemented correctly"

### What the Agent Does

1. **Reads** source code (no modifications)
2. **Analyzes** mathematical correctness
3. **Cross-checks** against NSH 2026 requirements
4. **Reports** findings with specific line references
5. **Classifies** severity (CRITICAL/WARNING/INFO)

---

## Architecture Overview

```
ACM Backend (NSH 2026 Debris Avoidance System)
├── Physics Engine (backend/physics/)
│   ├── propagator.py       — RK4 + J2 orbital propagation
│   ├── kepler.py           — Orbital element conversions
│   └── frames.py           — ECI/RTN/Geodetic transformations
│
├── Conjunction Detection (backend/conjunction/)
│   └── detector.py         — 3-layer CDM pipeline
│
├── Maneuver Planning (backend/maneuvers/)
│   ├── planner.py          — Evasion + recovery burn computation
│   ├── scheduler.py        — Constraint enforcement
│   └── fuel.py             — Tsiolkovsky equation
│
├── Communication (backend/comms/)
│   └── ground_stations.py  — LOS visibility checks
│
├── API (backend/api/)
│   ├── telemetry.py        — Orbital update ingestion
│   ├── maneuver.py         — Burn command interface
│   ├── simulate.py         — Timestep integration
│   └── visualization.py    — Ground track & heatmap
│
├── State Management
│   ├── state_store.py      — Satellite/debris state
│   └── models/schemas.py   — Data models
│
└── Configuration
    └── config.py           — Physical constants & thresholds
```

---

## Key Components & Their Responsibilities

### 1. Physics Engine (`backend/physics/`)

**Purpose**: Propagate orbits accurately with perturbations

| File | Function | Key Equation |
|------|----------|--------------|
| `propagator.py` | RK4 orbit integration | $\vec{a} = -\frac{μ}{r³}\vec{r} + \vec{a}_{J2}$ |
| `kepler.py` | Convert between orbital element representations | $a = -\frac{μ}{2E}$ |
| `frames.py` | Transform between reference frames | RTN, ECI, Geodetic |

**How to Use**:
```python
from backend.physics.propagator import propagate_steps
states = propagate_steps(initial_states, total_time_seconds, dt_seconds)

from backend.physics.kepler import state_to_keplerian, keplerian_to_state
kep = state_to_keplerian(cartesian_state)  # Extract orbital elements
state = keplerian_to_state(a, e, i, raan, argp, nu)  # Create state from elements
```

### 2. Conjunction Detection (`backend/conjunction/`)

**Purpose**: Find potential collision threats and generate CDMs

**3-Layer Pipeline**:
1. **Altitude filter**: Keep only debris near satellite altitude
2. **KD-tree scan**: Coarse temporal search for nearby objects (60s steps)
3. **Fine refinement**: Pinpoint Time of Closest Approach (1s steps)

**How to Use**:
```python
from backend.conjunction.detector import detect_conjunctions
cdms = detect_conjunctions(sat_ids, sat_states, debris_ids, debris_states, 
                           sim_time, horizon=86400.0)  # 24 hours

# Each CDM contains:
cdm.satellite_id          # Which satellite
cdm.debris_id             # Which debris object
cdm.tca                   # Unix timestamp of closest approach
cdm.miss_distance_km      # Minimum separation [km]
cdm.risk_level            # "CRITICAL" | "WARNING" | "SAFE"
cdm.relative_position     # Position offset at TCA [m]
cdm.relative_velocity_km_s # Relative speed [km/s]
```

### 3. Maneuver Planning (`backend/maneuvers/`)

**Purpose**: Design fuel-efficient evasion maneuvers

**Strategy**: Along-track Clohessy-Wiltshire burns minimize delta-v

**How to Use**:
```python
from backend.maneuvers.planner import compute_evasion_burn, compute_recovery_burn
from backend.maneuvers.fuel import fuel_consumed, can_afford_burn

# Plan evasion
evasion = compute_evasion_burn(sat_state, tca, rel_pos_at_tca, 
                               rel_vel_at_tca, current_time, earliest_burn_time)
# Returns: {"burnTime": unix_ts, "deltaV_vector": {...}, "dv_magnitude_km_s": float}

# Plan recovery to nominal slot
recovery = compute_recovery_burn(sat_state_after_evasion, nominal_slot_state, 
                                 evasion["burnTime"])

# Check fuel budget
if can_afford_burn(dv_km_s, sat_fuel_kg):
    # Execute burn
    fuel_cost = fuel_consumed(dv_km_s, sat.current_mass)
    sat.fuel_kg -= fuel_cost
```

### 4. State Management (`backend/state_store.py`)

**Purpose**: Track all satellites and debris

**Key Data Structures**:
```python
store.satellites: dict[str, Satellite]    # By ID
store.debris_states: np.ndarray           # (N, 6) for efficient ops
store.sim_time: float                     # Current simulation time (unix)
store.cdm_warnings: list[CDM]             # Active conjunction warnings
store.collision_log: list[dict]           # Collision history
store.maneuver_log: list[dict]            # Burn execution log
```

---

## Physical Constants Reference

**Location**: `backend/config.py`

| Constant | Value | Units | Meaning |
|----------|-------|-------|---------|
| MU | 398600.4418 | km³/s² | Earth gravitational parameter |
| RE | 6378.137 | km | Earth equatorial radius |
| J2 | 1.08263e-3 | — | J2 perturbation coefficient |
| ISP | 300 | s | Specific impulse |
| G0_MS | 9.80665 | m/s² | Standard gravity |
| MAX_DV | 0.015 | km/s | Maximum burn per maneuver (15 m/s) |
| D_CRIT | 0.1 | km | Collision threshold (100 m) |
| D_WARNING | 5.0 | km | Conjunction warning threshold |
| D_SAFE_TARGET | 1.0 | km | Target miss distance for maneuvers |
| COOLDOWN | 600 | s | Thruster recovery time |
| CONJUNCTION_HORIZON | 86400 | s | Prediction window (24 hours) |

---

## Critical Safety Thresholds

**These values are integrated throughout the system. DO NOT change without verification:**

1. **D_CRIT = 0.1 km**: Collision trigger at 100 meters separation
   - Used by: `simulator.py` collision detection
   - Risk level: "CRITICAL" in CDMs

2. **D_WARNING = 5.0 km**: Conjunction warning threshold
   - Used by: `detector.py` fine-scan trigger
   - Risk level: "WARNING" in CDMs

3. **MAX_DV = 0.015 km/s**: Maximum delta-v per burn
   - Used by: `planner.py`, `scheduler.py` burn validation
   - Physical limit: Thruster capability

4. **COOLDOWN = 600 s**: Minimum time between consecutive burns
   - Used by: `scheduler.py` burn validation
   - Physical reason: Thruster thermal management

5. **SIGNAL_DELAY = 10 s**: Ground station command lag
   - Used by: `scheduler.py`, `planner.py`
   - Physical reason: RF propagation + processing

---

## Common Tasks

### Task 1: Add a New Conjunction Detection Scenario

```python
# In backend/seed.py or test file:
from backend.physics.kepler import keplerian_to_state
from backend.conjunction.detector import detect_conjunctions

# Create satellite and debris on collision course
sat_state = keplerian_to_state(a=6778, e=0, i=51.6, raan=0, argp=0, nu=0)
deb_state = keplerian_to_state(a=6778, e=0, i=51.6, raan=0, argp=0, nu=0.05)

sat_states = np.array([sat_state])
debris_states = np.array([deb_state])

# Detect
cdms = detect_conjunctions(["SAT-1"], sat_states, ["DEB-1"], debris_states, 
                          sim_time=0, horizon=3600)
print(f"Found {len(cdms)} conjunctions")
```

### Task 2: Verify Fuel Budget for Maneuver

```python
from backend.maneuvers.fuel import fuel_consumed, can_afford_burn

# Check if satellite can perform a 0.01 km/s burn
sat_fuel_kg = 40.0  # Current fuel
dv_required = 0.01  # km/s

if can_afford_burn(dv_required, sat_fuel_kg, sat_dry_mass=500.0):
    cost = fuel_consumed(dv_required, 500.0 + sat_fuel_kg)
    print(f"Burn costs {cost:.2f} kg, leaving {sat_fuel_kg - cost:.2f} kg")
else:
    print("Insufficient fuel")
```

### Task 3: Convert Between Orbital Elements and Cartesian

```python
from backend.physics.kepler import state_to_keplerian, keplerian_to_state

# Start with Cartesian state
state = np.array([6778, 0, 0, 0, 7.546, 0])  # [km, km, km, km/s, km/s, km/s]

# Get orbital elements
kep = state_to_keplerian(state)
print(f"a={kep['a']:.1f} km, e={kep['e']:.4f}, i={np.degrees(kep['i']):.1f}°")

# Modify (e.g., increase true anomaly)
kep['nu'] += 0.1  # radians

# Back to Cartesian
state_new = keplerian_to_state(**kep)
```

### Task 4: Transform Between Reference Frames

```python
from backend.physics.frames import eci_to_rtn_matrix, rtn_to_eci, eci_to_geodetic, compute_gmst

# ECI to RTN (for maneuver planning)
r_eci = sat_state[:3]
v_eci = sat_state[3:]
R_eci2rtn = eci_to_rtn_matrix(r_eci, v_eci)
dv_rtn = np.array([0, 0.01, 0])  # Along-track burn
dv_eci = rtn_to_eci(dv_rtn, r_eci, v_eci)

# ECI to Geodetic (for ground track)
gmst = compute_gmst(sim_time)
lat, lon, alt = eci_to_geodetic(r_eci, gmst)
print(f"Satellite at {lat:.2f}°, {lon:.2f}°, {alt:.1f} km")
```

### Task 5: Run Simulation Step

```python
from backend.api.simulate import simulate_step
from backend.state_store import StateStore

store = StateStore()
# ... populate store with satellites and debris ...

# Step 300 seconds
result = await simulate_step({"step_seconds": 300})
print(f"Collisions: {result['collisions_detected']}")
print(f"Maneuvers: {result['maneuvers_executed']}")
print(f"CDM warnings active: {len(store.cdm_warnings)}")
```

---

## Testing Guidelines

### Run Unit Tests

```bash
cd backend
python -m pytest tests/test_propagator.py -v
python -m pytest tests/test_conjunction.py -v
python -m pytest tests/test_fuel.py -v
```

### Test Specific Scenarios

```python
# Test head-on collision detection
import numpy as np
from backend.physics.kepler import state_to_keplerian, keplerian_to_state
from backend.conjunction.detector import detect_conjunctions

# Two objects in same orbit, offset by small angle
a = 6778.0  # km (about 400 km altitude)
sat = keplerian_to_state(a, 0, 0, 0, 0, 0)
deb = keplerian_to_state(a, 0, 0, 0, 0, 0.001)  # 0.001 rad = ~7 km offset

result = detect_conjunctions(["SAT"], np.array([sat]), ["DEB"], np.array([deb]), 
                            sim_time=0, horizon=3600)
assert len(result) > 0 and result[0].risk_level in ["CRITICAL", "WARNING"]
print("✓ Collision detection test passed")
```

---

## Debugging Tips

### Uncommon: Propagator seems wrong

1. Check `DEFAULT_DT` and `BULK_DT` timesteps in config
2. Verify J2 coefficient value (typical: 1.08263e-3)
3. Run energy conservation test: `pytest tests/test_propagator.py::test_energy_conservation`

### CDM not detected

1. Check debris altitude is within ±50 km of satellite
2. Verify `CONJUNCTION_HORIZON` is long enough
3. Lower `KD_TREE_RADIUS` if you expect very close approaches
4. Run seeded conjunction tests in `seed.py`

### Maneuver rejected

1. Check fuel: `can_afford_burn(dv_km_s, sat_fuel_kg)`
2. Verify burn time > `current_time + SIGNAL_DELAY + COOLDOWN`
3. Ensure delta-v ≤ MAX_DV (0.015 km/s)

### Collision not prevented

1. Verify `D_CRIT = 0.1` km in config
2. Check if satellite reached EOL status (fuel < 5%)
3. Ensure autonomous scheduling is enabled in simulate.py
4. Lower `D_WARNING` threshold if conjunctions are being missed

---

## NSH 2026 Problem Statement Mapping

This implementation addresses all NSH 2026 core requirements:

| Requirement | Implementation | Key File |
|-------------|-----------------|----------|
| Orbital propagation | RK4 + J2 | propagator.py |
| Debris conjunction detection | 3-layer pipeline | detector.py |
| Autonomous maneuver planning | Evasion + recovery | planner.py |
| Multi-satellite constellation | StateStore dict | state_store.py |
| Real-time collision detection | D_CRIT threshold check | simulate.py |
| Fuel-optimal avoidance | Along-track CW burns | planner.py |
| Ground station communication | LOS checks + delays | ground_stations.py |
| Performance at scale | 10K debris + 55 sats | detector.py (O(N log N)) |

---

## Next Steps

### For New Features

1. **Use the custom agent**: Ask `@acm-backend-verifier` to validate your changes
2. **Follow the architecture**: New features should go in appropriate subdirectory
3. **Add tests**: All new code should have corresponding test cases
4. **Update config.py**: If adding new thresholds or parameters
5. **Document edge cases**: Comments explaining non-obvious logic

### For Bug Fixes

1. **Verify against spec**: Use agent to confirm current behavior isn't per design
2. **Add regression test**: Ensure bug doesn't happen again
3. **Check safety impact**: Verify fix doesn't violate constraints
4. **Run full test suite**: `pytest tests/`

### For Performance Tuning

1. **Profile conjunction detection**: Large debris populations are compute-heavy
2. **Optimize coarse timestep**: Balance accuracy vs. speed
3. **Consider debris clustering**: Spatial indexing might help
4. **Benchmark maneuver planning**: Evasion computation is physics-heavy

---

## References

- **NSH 2026 Problem Statement**: See requirements in code comments
- **Orbital Mechanics**: Curtis, *Orbital Mechanics for Engineering Students*
- **Conjunction Assessment**: NASA CONOPS documents
- **Relative Motion**: Clohessy-Wiltshire equations (used in planner.py)

---

**Last Updated**: 2026-03-27
**Maintainer**: ACM Backend Team
**Questions?** Use `@acm-backend-verifier` agent for technical validation
