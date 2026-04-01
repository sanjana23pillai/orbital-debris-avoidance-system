"""
Collision avoidance maneuver planner.
Computes fuel-optimal evasion + recovery burn pairs.
"""
import numpy as np
from backend.config import (
    COOLDOWN,
    D_SAFE_TARGET,
    GRAVEYARD_ALTITUDE_DELTA,
    MAX_DV,
    MU,
    SIGNAL_DELAY,
)
from backend.physics.frames import eci_to_rtn_matrix, rtn_to_eci
from backend.physics.propagator import rk4_step, propagate_steps


def _relative_motion_minimum_distance(
    sat_state: np.ndarray,
    debris_state: np.ndarray,
    start_time: float,
    horizon_s: float,
    step_s: float = 10.0,
) -> tuple[float, float]:
    """Propagate a satellite/debris pair and return the best miss distance and epoch."""
    sat = sat_state.reshape(1, 6).copy()
    debris = debris_state.reshape(1, 6).copy()
    best_dist = float(np.linalg.norm(sat[0, :3] - debris[0, :3]))
    best_time = start_time
    elapsed = 0.0

    while elapsed < horizon_s:
        step = min(step_s, horizon_s - elapsed)
        sat = rk4_step(sat, step)
        debris = rk4_step(debris, step)
        elapsed += step
        dist = float(np.linalg.norm(sat[0, :3] - debris[0, :3]))
        if dist < best_dist:
            best_dist = dist
            best_time = start_time + elapsed

    return best_dist, best_time


def verify_evasion_candidate(
    sat_state: np.ndarray,
    debris_state: np.ndarray,
    burn_time: float,
    current_time: float,
    delta_v_eci: np.ndarray,
    tca: float,
) -> dict:
    """Verify miss distance after an evasion candidate by re-propagating the pair."""
    dt_to_burn = max(0.0, burn_time - current_time)
    sat_at_burn = propagate_steps(sat_state.reshape(1, 6).copy(), dt_to_burn, 10.0)[0]
    debris_at_burn = propagate_steps(debris_state.reshape(1, 6).copy(), dt_to_burn, 10.0)[0]
    sat_after_burn = sat_at_burn.copy()
    sat_after_burn[3:] += delta_v_eci

    horizon = max(120.0, min(3600.0, tca - burn_time + 600.0))
    miss_after, verified_tca = _relative_motion_minimum_distance(
        sat_after_burn,
        debris_at_burn,
        burn_time,
        horizon,
    )
    miss_before, _ = _relative_motion_minimum_distance(
        sat_at_burn,
        debris_at_burn,
        burn_time,
        horizon,
    )
    return {
        "miss_before_km": float(miss_before),
        "miss_after_km": float(miss_after),
        "verified_tca": float(verified_tca),
        "outcome_verified": bool(miss_after > miss_before and miss_after >= D_SAFE_TARGET),
    }


def _candidate_unit_vectors() -> list[np.ndarray]:
    return [
        np.array([0.0, 1.0, 0.0]),
        np.array([0.0, -1.0, 0.0]),
        np.array([1.0, 1.0, 0.0]) / np.sqrt(2.0),
        np.array([-1.0, 1.0, 0.0]) / np.sqrt(2.0),
        np.array([0.0, 1.0, 1.0]) / np.sqrt(2.0),
        np.array([0.0, 1.0, -1.0]) / np.sqrt(2.0),
        np.array([1.0, 0.0, 0.0]),
        np.array([-1.0, 0.0, 0.0]),
        np.array([0.0, 0.0, 1.0]),
        np.array([0.0, 0.0, -1.0]),
    ]


def _projected_altitude_raise_km(
    sat_state: np.ndarray,
    burn_time: float,
    current_time: float,
    delta_v_eci: np.ndarray,
    horizon_s: float = 7200.0,
    step_s: float = 60.0,
) -> float:
    """Propagate after a burn and return the peak altitude gain over the horizon."""
    dt_to_burn = max(0.0, burn_time - current_time)
    sat_at_burn = propagate_steps(sat_state.reshape(1, 6).copy(), dt_to_burn, 10.0)[0]
    base_radius = float(np.linalg.norm(sat_at_burn[:3]))
    state = sat_at_burn.reshape(1, 6).copy()
    state[0, 3:] += delta_v_eci
    peak_raise = 0.0
    elapsed = 0.0

    while elapsed < horizon_s:
        step = min(step_s, horizon_s - elapsed)
        state = rk4_step(state, step)
        elapsed += step
        peak_raise = max(peak_raise, float(np.linalg.norm(state[0, :3]) - base_radius))

    return peak_raise


def compute_evasion_burn(
    sat_state: np.ndarray,
    debris_state: np.ndarray,
    tca: float,
    relative_position_at_tca: np.ndarray,
    relative_velocity_at_tca: np.ndarray,
    current_time: float,
    earliest_burn_time: float,
) -> dict:
    """
    Compute optimal evasion delta-v vector in ECI.

    Strategy: Along-track (transverse) burn is most fuel-efficient.
    dx ~= 3 * dv_T * (TCA - t_burn) for along-track displacement.
    We want dx = D_SAFE_TARGET (1 km).

    Returns:
        dict with burn_time, deltaV_vector (ECI), burn_id, dv_magnitude_km_s
    """
    candidate_times = []
    burn_floor = max(earliest_burn_time, current_time + SIGNAL_DELAY + 1.0)
    burn_ceiling = max(burn_floor, min(tca - 30.0, burn_floor + 600.0))
    trial_time = burn_floor
    while trial_time <= burn_ceiling + 1e-6:
        candidate_times.append(trial_time)
        trial_time += 60.0
    if not candidate_times:
        candidate_times = [burn_floor]

    rel_norm = max(float(np.linalg.norm(relative_position_at_tca)), 1e-6)
    magnitude_seeds = sorted({
        0.0005,
        0.0010,
        0.0020,
        0.0040,
        0.0080,
        min(MAX_DV, max(0.0008, D_SAFE_TARGET / max(60.0, 3.0 * (tca - burn_floor)))),
        min(MAX_DV, max(0.0008, rel_norm / max(1200.0, 6.0 * (tca - burn_floor)))),
        MAX_DV,
    })

    best_candidate = None
    best_score = None

    for burn_time in candidate_times:
        dt_to_burn = max(0.0, burn_time - current_time)
        sat_at_burn = propagate_steps(sat_state.reshape(1, 6).copy(), dt_to_burn, 10.0)[0]
        debris_at_burn = propagate_steps(debris_state.reshape(1, 6).copy(), dt_to_burn, 10.0)[0]
        rtn_matrix = eci_to_rtn_matrix(sat_at_burn[:3], sat_at_burn[3:])

        for direction in _candidate_unit_vectors():
            for dv_mag in magnitude_seeds:
                dv_rtn = direction * dv_mag
                dv_eci = rtn_to_eci(dv_rtn, sat_at_burn[:3], sat_at_burn[3:])
                verification = verify_evasion_candidate(
                    sat_state,
                    debris_state,
                    burn_time,
                    current_time,
                    dv_eci,
                    tca,
                )
                if not verification["outcome_verified"]:
                    continue
                score = (
                    round(float(np.linalg.norm(dv_eci)), 7),
                    round(burn_time, 3),
                    -round(verification["miss_after_km"], 6),
                )
                if best_score is None or score < best_score:
                    best_score = score
                    best_candidate = {
                        "burn_id": "EVASION_BURN",
                        "burnTime": burn_time,
                        "deltaV_vector": {"x": float(dv_eci[0]), "y": float(dv_eci[1]), "z": float(dv_eci[2])},
                        "dv_magnitude_km_s": float(np.linalg.norm(dv_eci)),
                        "status_after_burn": "EVADING",
                        "burn_frame": "RTN",
                        "verification": verification,
                    }

    if best_candidate is not None:
        return best_candidate

    # Fallback to the previous along-track logic if no candidate verified.
    r = sat_state[:3]
    v = sat_state[3:]
    t_burn = burn_floor
    dt_to_tca = max(60.0, tca - t_burn)
    dv_transverse = D_SAFE_TARGET / (3.0 * dt_to_tca)
    rtn_matrix = eci_to_rtn_matrix(r, v)
    rel_pos_rtn = rtn_matrix @ relative_position_at_tca
    sign = -1.0 if rel_pos_rtn[1] >= 0 else 1.0
    dv_rtn = np.array([0.0, sign * min(dv_transverse, MAX_DV), 0.0])
    dv_eci = rtn_to_eci(dv_rtn, r, v)
    verification = verify_evasion_candidate(
        sat_state,
        debris_state,
        t_burn,
        current_time,
        dv_eci,
        tca,
    )
    return {
        "burn_id": "EVASION_BURN",
        "burnTime": t_burn,
        "deltaV_vector": {"x": float(dv_eci[0]), "y": float(dv_eci[1]), "z": float(dv_eci[2])},
        "dv_magnitude_km_s": float(np.linalg.norm(dv_eci)),
        "status_after_burn": "EVADING",
        "burn_frame": "RTN",
        "verification": verification,
    }


def compute_recovery_burn(
    sat_state_after_evasion: np.ndarray,
    nominal_slot_state: np.ndarray,
    evasion_burn_time: float,
) -> dict:
    """
    Compute recovery burn to return satellite to nominal slot.
    Scheduled COOLDOWN seconds after evasion burn.

    Strategy: Apply roughly opposite delta-v to cancel drift.
    Fine-tune using position offset in RTN frame.
    """
    t_recovery = evasion_burn_time + COOLDOWN + 10.0  # 10s margin

    r = sat_state_after_evasion[:3]
    v = sat_state_after_evasion[3:]
    r_nom = nominal_slot_state[:3]

    drift = r - r_nom  # position offset
    rtn_matrix = eci_to_rtn_matrix(r, v)
    drift_rtn = rtn_matrix @ drift

    # Recovery: apply delta-v proportional to drift, targeting return in ~1 orbit
    t_recovery_window = 5400.0
    dv_rtn = np.array([
        -drift_rtn[0] / t_recovery_window,
        -2.0 * drift_rtn[1] / (3.0 * t_recovery_window),
        -drift_rtn[2] / t_recovery_window,
    ])

    dv_mag = np.linalg.norm(dv_rtn)
    if dv_mag > MAX_DV:
        dv_rtn *= MAX_DV / dv_mag

    dv_eci = rtn_to_eci(dv_rtn, r, v)

    verified_state = sat_state_after_evasion.reshape(1, 6).copy()
    dt_to_recovery = max(0.0, t_recovery - evasion_burn_time)
    if dt_to_recovery > 0.0:
        verified_state = propagate_steps(verified_state, dt_to_recovery, 10.0)
    verified_state[0, 3:] += dv_eci
    projected = propagate_steps(verified_state.copy(), 5400.0, 10.0)[0]
    final_drift = float(np.linalg.norm(projected[:3] - nominal_slot_state[:3]))

    return {
        "burn_id": "RECOVERY_BURN",
        "burnTime": t_recovery,
        "deltaV_vector": {"x": float(dv_eci[0]), "y": float(dv_eci[1]), "z": float(dv_eci[2])},
        "dv_magnitude_km_s": float(np.linalg.norm(dv_eci)),
        "status_after_burn": "RECOVERING",
        "burn_frame": "RTN",
        "verification": {
            "outcome_verified": bool(final_drift <= 10.0),
            "projected_drift_km": float(final_drift),
        },
    }


def compute_graveyard_burn(
    sat_state: np.ndarray,
    current_time: float,
    earliest_burn_time: float,
    altitude_raise_km: float = GRAVEYARD_ALTITUDE_DELTA,
) -> dict:
    """
    Raise the spacecraft into a slightly higher disposal orbit.
    A small prograde burn is sufficient for demo-grade graveyard handling.
    """
    r = sat_state[:3]
    v = sat_state[3:]
    radius = np.linalg.norm(r)
    target_radius = radius + altitude_raise_km

    v_circ = np.sqrt(MU / radius)
    transfer_speed = np.sqrt(MU * (2.0 / radius - 2.0 / (radius + target_radius)))
    dv_transverse = max(0.0, transfer_speed - v_circ)

    dv_rtn = np.array([0.0, min(dv_transverse, MAX_DV), 0.0])
    dv_eci = rtn_to_eci(dv_rtn, r, v)
    burn_time = max(earliest_burn_time, current_time + SIGNAL_DELAY + 1.0)
    projected_raise = _projected_altitude_raise_km(
        sat_state,
        burn_time,
        current_time,
        dv_eci,
    )
    outcome_verified = bool(projected_raise >= 0.8 * altitude_raise_km)

    return {
        "burn_id": "GRAVEYARD_BURN",
        "burnTime": burn_time,
        "deltaV_vector": {"x": float(dv_eci[0]), "y": float(dv_eci[1]), "z": float(dv_eci[2])},
        "dv_magnitude_km_s": float(np.linalg.norm(dv_eci)),
        "status_after_burn": "GRAVEYARD" if outcome_verified else "EOL",
        "burn_frame": "RTN",
        "verification": {
            "outcome_verified": outcome_verified,
            "target_altitude_raise_km": float(altitude_raise_km),
            "projected_altitude_raise_km": float(projected_raise),
        },
    }
