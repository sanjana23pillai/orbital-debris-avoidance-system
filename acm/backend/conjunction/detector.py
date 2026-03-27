"""
Three-layer conjunction detection pipeline.
Uses scipy.spatial.cKDTree for O(N log N) spatial queries.
"""
import numpy as np
from scipy.spatial import cKDTree
from dataclasses import dataclass
from backend.config import (
    D_CRIT, D_WARNING, KD_TREE_RADIUS, COARSE_DT, FINE_DT, CONJUNCTION_HORIZON,
)
from backend.physics.propagator import rk4_step, propagate_steps


@dataclass
class CDM:
    """Conjunction Data Message."""

    satellite_id: str
    debris_id: str
    tca: float                  # unix timestamp of closest approach
    miss_distance_km: float
    relative_velocity_km_s: float
    relative_position: np.ndarray  # at TCA, in ECI
    risk_level: str             # CRITICAL | WARNING | SAFE


def detect_conjunctions(
    sat_ids: list[str],
    sat_states: np.ndarray,
    debris_ids: list[str],
    debris_states: np.ndarray,
    sim_time: float,
    horizon: float = CONJUNCTION_HORIZON,
) -> list[CDM]:
    """
    Full conjunction detection pipeline.

    Args:
        sat_states: (M, 6) satellite states
        debris_states: (N, 6) debris states
        sim_time: current simulation time (unix)
        horizon: prediction horizon in seconds

    Returns:
        List of CDMs sorted by TCA.
    """
    cdms: list[CDM] = []
    if debris_states is None or len(debris_states) == 0 or len(sat_states) == 0:
        return cdms

    # === LAYER 1: Altitude band pre-filter ===
    sat_r = np.linalg.norm(sat_states[:, :3], axis=1)
    deb_r = np.linalg.norm(debris_states[:, :3], axis=1)
    sat_alt_range = (sat_r.min() - 50.0, sat_r.max() + 50.0)  # 50 km margin
    mask = (deb_r >= sat_alt_range[0]) & (deb_r <= sat_alt_range[1])
    filtered_debris = debris_states[mask]
    filtered_deb_ids = [debris_ids[i] for i in range(len(debris_ids)) if mask[i]]

    if len(filtered_debris) == 0:
        return cdms

    # === LAYER 2: Temporal KD-tree scan ===
    n_coarse_steps = int(horizon / COARSE_DT)
    current_sats = sat_states.copy()
    current_debris = filtered_debris.copy()

    flagged_pairs: dict[tuple[int, int], tuple[float, float]] = {}

    for step in range(min(n_coarse_steps, 1440)):  # cap at 1440 steps
        current_sats = rk4_step(current_sats, COARSE_DT)
        current_debris = rk4_step(current_debris, COARSE_DT)

        tree = cKDTree(current_debris[:, :3])
        t = sim_time + (step + 1) * COARSE_DT

        for sat_idx in range(len(current_sats)):
            sat_pos = current_sats[sat_idx, :3]
            nearby = tree.query_ball_point(sat_pos, r=KD_TREE_RADIUS)

            for deb_idx in nearby:
                dist = np.linalg.norm(sat_pos - current_debris[deb_idx, :3])
                pair_key = (sat_idx, deb_idx)
                if pair_key not in flagged_pairs or dist < flagged_pairs[pair_key][0]:
                    flagged_pairs[pair_key] = (dist, t)

    # === LAYER 3: Fine-grained TCA refinement ===
    for (sat_idx, deb_idx), (min_dist, coarse_tca) in flagged_pairs.items():
        if min_dist > D_WARNING:
            continue

        # Propagate both objects at fine resolution around coarse TCA
        window = 120.0  # ±60 seconds around coarse TCA
        t_start = coarse_tca - window / 2
        dt_from_sim = t_start - sim_time

        sat_state_local = propagate_steps(
            sat_states[sat_idx : sat_idx + 1].copy(), max(0, dt_from_sim), COARSE_DT
        )
        deb_state_local = propagate_steps(
            filtered_debris[deb_idx : deb_idx + 1].copy(), max(0, dt_from_sim), COARSE_DT
        )

        # Fine scan
        best_dist = 1e9
        best_t = coarse_tca
        best_rel_pos = np.zeros(3)
        best_rel_vel = np.zeros(3)

        s_state = sat_state_local.copy()
        d_state = deb_state_local.copy()

        for fine_step in range(int(window / FINE_DT)):
            s_state = rk4_step(s_state, FINE_DT)
            d_state = rk4_step(d_state, FINE_DT)
            rel_pos = s_state[0, :3] - d_state[0, :3]
            dist = np.linalg.norm(rel_pos)
            if dist < best_dist:
                best_dist = dist
                best_t = t_start + (fine_step + 1) * FINE_DT
                best_rel_pos = rel_pos.copy()
                best_rel_vel = (s_state[0, 3:] - d_state[0, 3:]).copy()

        # Classify risk
        if best_dist < D_CRIT:
            risk = "CRITICAL"
        elif best_dist < D_WARNING:
            risk = "WARNING"
        else:
            risk = "SAFE"

        if risk != "SAFE":
            cdms.append(CDM(
                satellite_id=sat_ids[sat_idx],
                debris_id=filtered_deb_ids[deb_idx],
                tca=best_t,
                miss_distance_km=best_dist,
                relative_velocity_km_s=np.linalg.norm(best_rel_vel),
                relative_position=best_rel_pos,
                risk_level=risk,
            ))

    cdms.sort(key=lambda c: c.tca)
    return cdms
