"""Deterministic benchmark helpers for judge-facing technical proof."""
from __future__ import annotations

from time import perf_counter
import numpy as np

from backend.config import BULK_DT, DEFAULT_DT, RE
from backend.conjunction.detector import detect_conjunctions
from backend.physics.propagator import propagate_steps
from backend.physics.kepler import keplerian_to_state
from backend.seed import seed_data
from backend.state_store import StateStore


def _expand_debris(store: StateStore, target_count: int) -> None:
    """Expand the debris population deterministically with plausible new orbital states."""
    current_count = len(store.debris_ids)
    if current_count >= target_count or store.debris_states is None:
        return

    rng = np.random.default_rng(24032026 + target_count)
    states = [state.copy() for state in store.debris_states]
    ids = list(store.debris_ids)
    next_index = len(ids) + 1

    while len(ids) < target_count:
        altitude = rng.uniform(280.0, 1400.0)
        eccentricity = rng.uniform(0.0, 0.04)
        inclination = np.radians(rng.uniform(0.0, 120.0))
        raan = np.radians(rng.uniform(0.0, 360.0))
        argp = np.radians(rng.uniform(0.0, 360.0))
        nu = np.radians(rng.uniform(0.0, 360.0))
        state = keplerian_to_state(RE + altitude, eccentricity, inclination, raan, argp, nu)
        states.append(state)
        ids.append(f"DEB-BENCH-{next_index:06d}")
        next_index += 1

    store.debris_states = np.array(states[:target_count])
    store.debris_ids = ids[:target_count]


def _seed_benchmark_store(target_debris: int) -> StateStore:
    store = StateStore()
    seed_data(store)
    _expand_debris(store, target_debris)
    return store


def run_benchmarks() -> dict:
    """Run deterministic conjunction and propagation benchmarks."""
    results = []

    for debris_count in (10000, 25000, 50000):
        store = _seed_benchmark_store(debris_count)
        sat_ids = store.get_satellite_ids()
        sat_states = store.get_all_satellite_states()

        scan_start = perf_counter()
        cdms = detect_conjunctions(
            sat_ids,
            sat_states,
            store.debris_ids,
            store.debris_states,
            store.sim_time,
            horizon=7200.0,
        )
        scan_ms = (perf_counter() - scan_start) * 1000.0

        step_start = perf_counter()
        propagated_sats = propagate_steps(sat_states.copy(), 300.0, DEFAULT_DT)
        propagated_debris = propagate_steps(store.debris_states.copy(), 300.0, BULK_DT)
        detect_conjunctions(
            sat_ids,
            propagated_sats,
            store.debris_ids,
            propagated_debris,
            store.sim_time + 300.0,
            horizon=3600.0,
        )
        step_ms = (perf_counter() - step_start) * 1000.0

        results.append({
            "scenario": f"55 sats / {debris_count:,} debris",
            "satellites": len(sat_ids),
            "debris": debris_count,
            "objects_processed": len(sat_ids) + debris_count,
            "warnings_detected": len(cdms),
            "critical_detected": sum(1 for cdm in cdms if cdm.risk_level == "CRITICAL"),
            "conjunction_scan_ms": round(scan_ms, 2),
            "simulation_step_ms": round(step_ms, 2),
        })

    return {
        "status": "OK",
        "results": results,
    }
