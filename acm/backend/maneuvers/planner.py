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


def compute_evasion_burn(
    sat_state: np.ndarray,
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
    r = sat_state[:3]
    v = sat_state[3:]

    # Burn as early as possible for minimum delta-v
    t_burn = max(earliest_burn_time, current_time + SIGNAL_DELAY + 1.0)
    dt_to_tca = tca - t_burn

    if dt_to_tca <= 0:
        # TCA already passed or imminent - emergency radial shunt
        dt_to_tca = 60.0

    # Required along-track delta-v (CW equations first-order approximation)
    dv_transverse = D_SAFE_TARGET / (3.0 * dt_to_tca)

    # Determine direction: push away from the debris
    rtn_matrix = eci_to_rtn_matrix(r, v)
    rel_pos_rtn = rtn_matrix @ relative_position_at_tca

    # If debris is ahead (+T), burn retrograde (-T) to fall behind
    sign = -1.0 if rel_pos_rtn[1] >= 0 else 1.0

    dv_rtn = np.array([0.0, sign * dv_transverse, 0.0])

    # Clamp to max delta-v
    dv_mag = np.linalg.norm(dv_rtn)
    if dv_mag > MAX_DV:
        dv_rtn = dv_rtn * (MAX_DV / dv_mag)

    # Convert to ECI
    dv_eci = rtn_to_eci(dv_rtn, r, v)

    return {
        "burn_id": "EVASION_BURN",
        "burnTime": t_burn,
        "deltaV_vector": {"x": float(dv_eci[0]), "y": float(dv_eci[1]), "z": float(dv_eci[2])},
        "dv_magnitude_km_s": float(np.linalg.norm(dv_eci)),
        "status_after_burn": "EVADING",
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

    return {
        "burn_id": "RECOVERY_BURN",
        "burnTime": t_recovery,
        "deltaV_vector": {"x": float(dv_eci[0]), "y": float(dv_eci[1]), "z": float(dv_eci[2])},
        "dv_magnitude_km_s": float(np.linalg.norm(dv_eci)),
        "status_after_burn": "RECOVERING",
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

    return {
        "burn_id": "GRAVEYARD_BURN",
        "burnTime": max(earliest_burn_time, current_time + SIGNAL_DELAY + 1.0),
        "deltaV_vector": {"x": float(dv_eci[0]), "y": float(dv_eci[1]), "z": float(dv_eci[2])},
        "dv_magnitude_km_s": float(np.linalg.norm(dv_eci)),
        "status_after_burn": "GRAVEYARD",
    }
