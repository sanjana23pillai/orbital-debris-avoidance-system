"""
Maneuver scheduling helpers with sequence validation, projected fuel checks,
and line-of-sight validation at the actual burn epoch.
"""
from datetime import datetime
import numpy as np

from backend.config import COOLDOWN, DRY_MASS, MAX_DV, SIGNAL_DELAY
from backend.maneuvers.fuel import can_afford_burn, fuel_consumed
from backend.physics.propagator import propagate_steps


def parse_burn_time(value: str | float | int) -> float:
    """Accept either ISO-8601 or unix timestamps."""
    if isinstance(value, str):
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()
        except ValueError as exc:
            raise ValueError(f"Invalid burnTime: {value}") from exc
    return float(value)


def normalize_burn(satellite_id: str, burn: dict) -> dict:
    """Convert burn payloads into a consistent internal representation."""
    return {
        "satellite_id": satellite_id,
        "burn_id": burn.get("burn_id", ""),
        "burnTime": parse_burn_time(burn.get("burnTime", 0)),
        "deltaV_vector": {
            "x": float(burn.get("deltaV_vector", {}).get("x", 0.0)),
            "y": float(burn.get("deltaV_vector", {}).get("y", 0.0)),
            "z": float(burn.get("deltaV_vector", {}).get("z", 0.0)),
        },
        "status_after_burn": burn.get("status_after_burn"),
        "autonomous": bool(burn.get("autonomous", False)),
        "reason": burn.get("reason", ""),
        "action_status": burn.get("action_status", ""),
        "target_debris_id": burn.get("target_debris_id") or burn.get("linked_debris_id"),
        "burn_frame": burn.get("burn_frame", "ECI"),
        "verification": burn.get("verification", {}),
        "outcome_verified": bool(burn.get("outcome_verified", False)),
    }


def validate_burn_sequence(
    burns: list[dict],
    satellite,
    current_time: float,
    los_checker=None,
    require_los: bool = True,
    reserve_fraction: float = 0.05,
) -> tuple[bool, dict]:
    """
    Validate an ordered maneuver sequence against timing, LOS, and fuel.
    The spacecraft is propagated forward between burns for more realistic LOS checks.
    """
    if not burns:
        return False, {
            "ground_station_los": False,
            "sufficient_fuel": False,
            "projected_mass_remaining_kg": round(satellite.current_mass, 2),
            "reasons": ["No burns provided"],
        }

    projected_state = satellite.state.reshape(1, 6).copy()
    projected_fuel = satellite.fuel_kg
    projected_last_burn = satellite.last_burn_time
    projected_time = current_time

    los_ok = True
    fuel_ok = True
    reasons: list[str] = []

    for burn in sorted(burns, key=lambda item: item["burnTime"]):
        burn_time = burn["burnTime"]
        dv = np.array([
            burn["deltaV_vector"]["x"],
            burn["deltaV_vector"]["y"],
            burn["deltaV_vector"]["z"],
        ])
        dv_mag = float(np.linalg.norm(dv))

        if burn_time < current_time:
            reasons.append(f"{burn['burn_id']}: burn time is in the past")
            continue

        if burn_time < current_time + SIGNAL_DELAY:
            reasons.append(
                f"{burn['burn_id']}: burn time must be at least {SIGNAL_DELAY:.0f}s ahead"
            )
            continue

        if projected_last_burn > -1e8 and burn_time < projected_last_burn + COOLDOWN:
            remaining = projected_last_burn + COOLDOWN - burn_time
            reasons.append(f"{burn['burn_id']}: cooldown violation ({remaining:.0f}s remaining)")
            continue

        if dv_mag > MAX_DV:
            reasons.append(
                f"{burn['burn_id']}: delta-v {dv_mag * 1000.0:.2f} m/s exceeds limit"
            )
            continue

        dt = burn_time - projected_time
        if dt > 0.0:
            projected_state = propagate_steps(projected_state, dt, dt=min(10.0, max(1.0, dt)))
            projected_time = burn_time

        if require_los and los_checker:
            los_result = los_checker(projected_state[0], burn_time)
            visible = bool(los_result) if not isinstance(los_result, tuple) else bool(los_result[0])
            if not visible:
                los_ok = False
                reasons.append(f"{burn['burn_id']}: no ground-station LOS at burn time")

        if not can_afford_burn(
            dv_mag,
            projected_fuel,
            sat_dry_mass=DRY_MASS,
            reserve_fraction=reserve_fraction,
        ):
            fuel_ok = False
            reasons.append(f"{burn['burn_id']}: insufficient fuel for projected sequence")
        else:
            cost = fuel_consumed(dv_mag, DRY_MASS + projected_fuel)
            projected_fuel = max(0.0, projected_fuel - cost)
            projected_state[0, 3:] += dv

        projected_last_burn = burn_time

    is_valid = not reasons
    return is_valid, {
        "ground_station_los": los_ok,
        "sufficient_fuel": fuel_ok,
        "projected_mass_remaining_kg": round(DRY_MASS + projected_fuel, 2),
        "reasons": reasons,
    }


def schedule_burn_sequence(
    satellite_id: str,
    burns: list[dict],
    store,
    los_checker=None,
    require_los: bool = True,
    reserve_fraction: float = 0.05,
) -> tuple[bool, dict]:
    """Validate and enqueue a maneuver sequence for one satellite."""
    satellite = store.satellites.get(satellite_id)
    if satellite is None:
        return False, {
            "ground_station_los": False,
            "sufficient_fuel": False,
            "projected_mass_remaining_kg": 0.0,
            "reasons": [f"Unknown satellite {satellite_id}"],
        }

    try:
        normalized = [normalize_burn(satellite_id, burn) for burn in burns]
    except ValueError as exc:
        return False, {
            "ground_station_los": False,
            "sufficient_fuel": False,
            "projected_mass_remaining_kg": round(satellite.current_mass, 2),
            "reasons": [str(exc)],
        }
    is_valid, validation = validate_burn_sequence(
        normalized,
        satellite,
        store.sim_time,
        los_checker=los_checker,
        require_los=require_los,
        reserve_fraction=reserve_fraction,
    )
    if not is_valid:
        return False, validation

    existing_pairs = {
        (queued.get("burn_id", ""), float(queued.get("burnTime", 0.0)))
        for queued in satellite.maneuver_queue
    }
    duplicate_reasons = []
    for burn in normalized:
        burn_pair = (burn["burn_id"], float(burn["burnTime"]))
        if burn_pair in existing_pairs:
            duplicate_reasons.append(f"{burn['burn_id']}: duplicate burn already queued")
        elif any(queued.get("burn_id") == burn["burn_id"] for queued in satellite.maneuver_queue):
            duplicate_reasons.append(f"{burn['burn_id']}: burn id already queued")

    if duplicate_reasons:
        return False, {
            "ground_station_los": validation["ground_station_los"],
            "sufficient_fuel": validation["sufficient_fuel"],
            "projected_mass_remaining_kg": validation["projected_mass_remaining_kg"],
            "reasons": duplicate_reasons,
        }

    satellite.maneuver_queue.extend(normalized)
    satellite.maneuver_queue.sort(key=lambda burn: burn["burnTime"])
    return True, validation
