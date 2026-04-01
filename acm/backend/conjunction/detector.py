"""
Three-layer conjunction detection pipeline.
Uses scipy.spatial.cKDTree for screened O(N log N) spatial queries and
captures conjunction geometry in both ECI and RTN frames.
"""
import numpy as np
from scipy.spatial import cKDTree
from dataclasses import dataclass
from backend.config import (
    D_CRIT, D_WARNING, KD_TREE_RADIUS, COARSE_DT, FINE_DT, CONJUNCTION_HORIZON,
)
from backend.physics.frames import eci_to_rtn_matrix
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
    relative_velocity: np.ndarray  # at TCA, in ECI
    relative_position_rtn: np.ndarray
    relative_velocity_rtn: np.ndarray
    approach_direction_rtn: str
    risk_level: str             # CRITICAL | WARNING | SAFE


def _approach_direction_rtn(relative_velocity_rtn: np.ndarray) -> str:
    """
    Classify the incoming approach direction in the satellite RTN frame.

    We use the negative of relative velocity so the label describes where the
    threat is arriving from, not where it is moving toward after passing.
    """
    if relative_velocity_rtn is None or np.linalg.norm(relative_velocity_rtn) < 1e-9:
        return "UNKNOWN"
    x, y, z = -np.asarray(relative_velocity_rtn, dtype=float)
    axis = int(np.argmax(np.abs([x, y, z])))
    if axis == 1:
        return "PROGRADE" if y >= 0 else "RETROGRADE"
    if axis == 0:
        return "RADIAL" if x >= 0 else "ANTI-RAD"
    return "NORMAL+" if z >= 0 else "NORMAL-"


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
    sat_radial_speed = np.abs(np.einsum("ij,ij->i", sat_states[:, :3], sat_states[:, 3:]) / np.clip(sat_r, 1e-9, None))
    deb_radial_speed = np.abs(np.einsum("ij,ij->i", debris_states[:, :3], debris_states[:, 3:]) / np.clip(deb_r, 1e-9, None))
    screening_margin = max(
        50.0,
        min(
            600.0,
            0.25 * horizon * (float(np.max(sat_radial_speed, initial=0.0)) + float(np.max(deb_radial_speed, initial=0.0))),
        ),
    )
    sat_alt_range = (sat_r.min() - screening_margin, sat_r.max() + screening_margin)
    mask = (deb_r >= sat_alt_range[0]) & (deb_r <= sat_alt_range[1])
    filtered_debris = debris_states[mask]
    filtered_deb_ids = [debris_ids[i] for i in range(len(debris_ids)) if mask[i]]

    if len(filtered_debris) == 0:
        return cdms

    # === LAYER 2: Temporal KD-tree scan ===
    n_coarse_steps = max(1, int(np.ceil(horizon / COARSE_DT)))
    current_sats = sat_states.copy()
    current_debris = filtered_debris.copy()
    debris_speed_bound = float(np.max(np.linalg.norm(filtered_debris[:, 3:], axis=1))) if len(filtered_debris) else 0.0

    flagged_pairs: dict[tuple[int, int], tuple[float, float]] = {}

    for step in range(n_coarse_steps):
        current_sats = rk4_step(current_sats, COARSE_DT)
        current_debris = rk4_step(current_debris, COARSE_DT)

        tree = cKDTree(current_debris[:, :3])
        t = sim_time + (step + 1) * COARSE_DT

        for sat_idx in range(len(current_sats)):
            sat_pos = current_sats[sat_idx, :3]
            sat_speed = float(np.linalg.norm(current_sats[sat_idx, 3:]))
            screening_radius = max(
                KD_TREE_RADIUS,
                D_WARNING + 0.5 * (sat_speed + debris_speed_bound) * COARSE_DT,
            )
            nearby = tree.query_ball_point(sat_pos, r=screening_radius)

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
        best_rel_pos_rtn = np.zeros(3)
        best_rel_vel_rtn = np.zeros(3)
        best_direction = "UNKNOWN"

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
                rtn = eci_to_rtn_matrix(s_state[0, :3], s_state[0, 3:])
                best_rel_pos_rtn = rtn @ best_rel_pos
                best_rel_vel_rtn = rtn @ best_rel_vel
                best_direction = _approach_direction_rtn(best_rel_vel_rtn)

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
                relative_velocity=best_rel_vel,
                relative_position_rtn=best_rel_pos_rtn,
                relative_velocity_rtn=best_rel_vel_rtn,
                approach_direction_rtn=best_direction,
                risk_level=risk,
            ))

    cdms.sort(key=lambda c: c.tca)
    return cdms
