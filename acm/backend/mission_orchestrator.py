"""Shared mission orchestration helpers for startup, demo reset, and autonomy."""
from __future__ import annotations

from datetime import datetime, timezone
import numpy as np

from backend.config import (
    CONJUNCTION_HORIZON,
    COOLDOWN,
    D_SAFE_TARGET,
    SIGNAL_DELAY,
)
from backend.conjunction.detector import detect_conjunctions
from backend.maneuvers.planner import (
    compute_evasion_burn,
    compute_graveyard_burn,
    compute_recovery_burn,
)
from backend.maneuvers.scheduler import schedule_burn_sequence
from backend.physics.propagator import propagate_steps
from backend.seed import seed_data

PRESET_METADATA = {
    "critical_conjunction": {
        "title": "Critical Conjunction",
        "description": "An imminent close approach triggers autonomous evasion and recovery planning.",
    },
    "blackout_no_los": {
        "title": "Blackout / No LOS",
        "description": "The ACM demonstrates autonomous threat handling while the spacecraft is outside ground-station contact.",
    },
    "recovery_to_slot": {
        "title": "Recovery to Slot",
        "description": "A previously evading satellite completes maneuver execution and returns to its assigned orbital box.",
    },
    "low_fuel_graveyard": {
        "title": "Low Fuel / Graveyard",
        "description": "A low-fuel spacecraft preserves safety by transitioning toward end-of-life disposal.",
    },
}


def _set_demo_context(store, preset: str) -> None:
    metadata = PRESET_METADATA.get(preset, PRESET_METADATA["critical_conjunction"])
    store.demo_context = {
        "preset": preset,
        "title": metadata["title"],
        "description": metadata["description"],
    }


def has_pending_burn(satellite, burn_id: str) -> bool:
    """Check whether a named burn is already queued for a satellite."""
    return any(burn.get("burn_id") == burn_id for burn in satellite.maneuver_queue)


def refresh_conjunction_warnings(store, horizon: float = CONJUNCTION_HORIZON):
    """Recompute active CDMs from the current propagated state."""
    if store.debris_states is None or len(store.satellites) == 0:
        store.cdm_warnings = []
        return []

    sat_states = store.get_all_satellite_states()
    sat_ids = store.get_satellite_ids()
    store.cdm_warnings = detect_conjunctions(
        sat_ids,
        sat_states,
        store.debris_ids,
        store.debris_states,
        store.sim_time,
        horizon=horizon,
    )
    return store.cdm_warnings


def propagated_nominal_state(store, satellite, target_time: float | None = None) -> np.ndarray:
    """Propagate the assigned nominal slot to the requested simulation epoch."""
    if target_time is None:
        target_time = store.sim_time
    if store.sim_start_time <= 0.0 or target_time <= store.sim_start_time:
        return satellite.nominal_slot.copy()
    dt = target_time - store.sim_start_time
    return propagate_steps(satellite.nominal_slot.reshape(1, 6), dt, 10.0)[0]


def queue_autonomous_recovery(store, satellite) -> bool:
    """Queue a recovery burn when a spacecraft has drifted outside its slot."""
    if satellite.status in ("EOL", "GRAVEYARD"):
        return False
    if has_pending_burn(satellite, "RECOVERY_BURN"):
        return False

    earliest = max(store.sim_time + SIGNAL_DELAY, satellite.last_burn_time + COOLDOWN)
    target_slot = propagated_nominal_state(store, satellite, earliest)
    recovery = compute_recovery_burn(satellite.state, target_slot, earliest)
    recovery["burnTime"] = earliest
    recovery["autonomous"] = True
    recovery["reason"] = "station_keeping recovery toward assigned slot"
    recovery["action_status"] = "recovery_queued"
    recovery["outcome_verified"] = bool(recovery.get("verification", {}).get("outcome_verified", False))

    ok, _ = schedule_burn_sequence(
        satellite.id,
        [recovery],
        store,
        require_los=False,
    )
    if ok:
        satellite.status = "RECOVERING"
        if not recovery["outcome_verified"]:
            follow_time = earliest + 1800.0
            follow_target = propagated_nominal_state(store, satellite, follow_time)
            recovery_follow = compute_recovery_burn(satellite.state, follow_target, follow_time - COOLDOWN - 10.0)
            recovery_follow["burnTime"] = follow_time
            recovery_follow["autonomous"] = True
            recovery_follow["reason"] = "secondary recovery trim toward assigned slot"
            recovery_follow["action_status"] = "recovery_queued"
            recovery_follow["outcome_verified"] = bool(recovery_follow.get("verification", {}).get("outcome_verified", False))
            schedule_burn_sequence(
                satellite.id,
                [recovery_follow],
                store,
                require_los=False,
            )
        store.log_event(
            kind="recovery_queued",
            severity="info",
            satellite_id=satellite.id,
            summary=f"Recovery burn queued for {satellite.id}",
        )
    return ok


def queue_graveyard_burn(store, satellite) -> bool:
    """Queue a final disposal burn or mark the satellite as EOL if impossible."""
    if satellite.status in ("EOL", "GRAVEYARD") or has_pending_burn(satellite, "GRAVEYARD_BURN"):
        return False

    earliest = max(store.sim_time + SIGNAL_DELAY, satellite.last_burn_time + COOLDOWN)
    burn = compute_graveyard_burn(satellite.state, store.sim_time, earliest)
    burn["autonomous"] = True
    burn["reason"] = "end_of_life disposal to graveyard orbit"
    burn["action_status"] = "graveyard_queued"

    ok, validation = schedule_burn_sequence(
        satellite.id,
        [burn],
        store,
        require_los=False,
        reserve_fraction=0.0,
    )
    if ok:
        store.log_event(
            kind="graveyard_queued",
            severity="warning",
            satellite_id=satellite.id,
            summary=f"Final disposal maneuver queued for {satellite.id}",
            metadata={
                "outcome_verified": bool(burn.get("verification", {}).get("outcome_verified", False)),
                "target_altitude_raise_km": burn.get("verification", {}).get("target_altitude_raise_km"),
                "projected_altitude_raise_km": burn.get("verification", {}).get("projected_altitude_raise_km"),
            },
        )
        return True

    satellite.status = "EOL"
    store.log_event(
        kind="eol",
        severity="critical",
        satellite_id=satellite.id,
        summary=f"{satellite.id} reached EOL without disposal burn",
        metadata={"reasons": validation["reasons"]},
    )
    return False


def queue_critical_responses(store) -> int:
    """Autonomously queue evasion and recovery for all critical conjunctions."""
    queued = 0

    for cdm in store.cdm_warnings:
        if cdm.risk_level != "CRITICAL":
            continue

        satellite = store.satellites.get(cdm.satellite_id)
        if satellite is None or satellite.status in ("EOL", "GRAVEYARD"):
            continue
        if has_pending_burn(satellite, "EVASION_BURN"):
            continue

        earliest = max(store.sim_time + SIGNAL_DELAY, satellite.last_burn_time + COOLDOWN)
        debris_index = store.debris_ids.index(cdm.debris_id)
        debris_state = store.debris_states[debris_index]
        evasion = compute_evasion_burn(
            satellite.state,
            debris_state,
            cdm.tca,
            cdm.relative_position,
            cdm.relative_velocity,
            store.sim_time,
            earliest,
        )
        evasion["autonomous"] = True
        evasion["reason"] = f"critical conjunction with {cdm.debris_id}"
        evasion["target_debris_id"] = cdm.debris_id
        evasion["predicted_miss_before_km"] = float(evasion.get("verification", {}).get("miss_before_km", cdm.miss_distance_km))
        evasion["predicted_miss_after_km"] = float(evasion.get("verification", {}).get("miss_after_km", max(D_SAFE_TARGET, cdm.miss_distance_km)))
        evasion["action_status"] = "evasion_queued"
        evasion["outcome_verified"] = bool(evasion.get("verification", {}).get("outcome_verified", False))

        projected_state = satellite.state.copy()
        projected_state[3:] += np.array([
            evasion["deltaV_vector"]["x"],
            evasion["deltaV_vector"]["y"],
            evasion["deltaV_vector"]["z"],
        ])
        target_slot = propagated_nominal_state(
            store,
            satellite,
            evasion["burnTime"] + COOLDOWN + 10.0,
        )
        recovery = compute_recovery_burn(projected_state, target_slot, evasion["burnTime"])
        recovery["autonomous"] = True
        recovery["reason"] = "post-evasion recovery toward assigned slot"
        recovery["linked_debris_id"] = cdm.debris_id
        recovery["action_status"] = "recovery_queued"
        recovery["outcome_verified"] = bool(recovery.get("verification", {}).get("outcome_verified", False))

        ok, validation = schedule_burn_sequence(
            satellite.id,
            [evasion, recovery],
            store,
            require_los=False,
        )
        if ok:
            satellite.status = "EVADING"
            queued += 1
            store.log_event(
                kind="conjunction",
                severity="warning",
                satellite_id=satellite.id,
                summary=(
                    f"Autonomous evasion queued for {satellite.id} "
                    f"vs {cdm.debris_id} ({cdm.miss_distance_km:.3f} km)"
                ),
                metadata={
                    "debris_id": cdm.debris_id,
                    "tca": datetime.fromtimestamp(cdm.tca, tz=timezone.utc).isoformat().replace("+00:00", "Z"),
                    "miss_distance_km": round(float(cdm.miss_distance_km), 4),
                },
            )
        else:
            store.log_event(
                kind="conjunction",
                severity="critical",
                satellite_id=satellite.id,
                summary=f"Unable to queue autonomous evasion for {satellite.id}",
                metadata={"reasons": validation["reasons"]},
            )

    return queued


def initialize_seeded_demo(store, reason: str = "startup", horizon: float = 21600.0) -> dict:
    """Reset, reseed, detect conjunctions, and pre-queue autonomy for demos/judging."""
    seed_data(store)
    _set_demo_context(store, "critical_conjunction")
    cdms = refresh_conjunction_warnings(store, horizon=horizon)
    queued = queue_critical_responses(store)
    store.record_metrics_snapshot()

    critical = sum(1 for cdm in cdms if cdm.risk_level == "CRITICAL")
    warning = sum(1 for cdm in cdms if cdm.risk_level == "WARNING")
    store.log_event(
        kind=reason,
        severity="info",
        summary=(
            f"Seeded demo ready: {len(store.satellites)} satellites, {len(store.debris_ids)} debris, "
            f"{critical} critical and {warning} warning CDMs, {queued} evasions queued"
        ),
    )
    store.control_state.update({
        "paused": False,
        "speed": 1,
        "last_action": reason,
    })
    return {
        "timestamp": datetime.fromtimestamp(store.sim_time, tz=timezone.utc).isoformat().replace("+00:00", "Z"),
        "satellites": len(store.satellites),
        "debris": len(store.debris_ids),
        "critical_cdms": critical,
        "warning_cdms": warning,
        "queued_evasions": queued,
    }


async def load_demo_preset(store, preset_name: str) -> dict:
    """Load a deterministic preset scenario for judging and demos."""
    preset_name = preset_name.lower()
    if preset_name not in PRESET_METADATA:
        preset_name = "critical_conjunction"

    summary = initialize_seeded_demo(store, reason=f"preset_{preset_name}")
    _set_demo_context(store, preset_name)

    if preset_name == "blackout_no_los":
        from backend.api.simulate import advance_simulation

        for _ in range(12):
            if any(item.get("current_contact_state") == "BLACKOUT" for item in refresh_active_cdm_view(store)):
                break
            await advance_simulation(300.0)

    elif preset_name == "recovery_to_slot":
        from backend.api.simulate import advance_simulation
        await advance_simulation(1200.0)

    elif preset_name == "low_fuel_graveyard":
        target = store.satellites.get("SAT-Alpha-55") or next(iter(store.satellites.values()))
        target.fuel_kg = min(target.fuel_kg, 2.3)
        queue_graveyard_burn(store, target)
        store.log_event(
            kind="preset",
            severity="warning",
            satellite_id=target.id,
            summary=f"{target.id} forced into low-fuel graveyard scenario",
        )

    summary.update({
        "preset": store.demo_context["preset"],
        "title": store.demo_context["title"],
        "description": store.demo_context["description"],
        "timestamp": datetime.fromtimestamp(store.sim_time, tz=timezone.utc).isoformat().replace("+00:00", "Z"),
    })
    return summary


def refresh_active_cdm_view(store) -> list[dict]:
    """Lightweight CDM inspection helper used by preset orchestration."""
    items = []
    for cdm in store.cdm_warnings:
        satellite = store.satellites.get(cdm.satellite_id)
        if satellite is None:
            continue
        items.append({
            "satellite_id": cdm.satellite_id,
            "debris_id": cdm.debris_id,
            "current_contact_state": "BLACKOUT" if satellite.current_contact_station == "BLACKOUT" else "CONTACT",
        })
    return items
