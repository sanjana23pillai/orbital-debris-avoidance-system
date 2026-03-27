"""
Simulation step endpoint - propagates the fleet, executes queued maneuvers,
detects conjunctions, and autonomously plans evasion / recovery / EOL burns.
"""
from datetime import datetime, timezone
import numpy as np
from fastapi import APIRouter

from backend.comms.ground_stations import load_ground_stations, visible_stations
from backend.config import (
    BULK_DT,
    COOLDOWN,
    D_CRIT,
    DEFAULT_DT,
    FUEL_EOL_FRACTION,
    INIT_FUEL,
    SIGNAL_DELAY,
    SK_RADIUS,
)
from backend.conjunction.detector import detect_conjunctions
from backend.maneuvers.fuel import fuel_consumed
from backend.maneuvers.planner import (
    compute_evasion_burn,
    compute_graveyard_burn,
    compute_recovery_burn,
)
from backend.maneuvers.scheduler import schedule_burn_sequence
from backend.models.schemas import SimulatePayload, SimulateResponse
from backend.physics.frames import compute_gmst
from backend.physics.propagator import propagate_steps
from backend.state_store import StateStore

router = APIRouter()
store: StateStore | None = None
ground_stations: list[dict] | None = None


def init(state_store: StateStore) -> None:
    global store, ground_stations
    store = state_store
    ground_stations = load_ground_stations()


def _has_pending_burn(satellite, burn_id: str) -> bool:
    return any(burn.get("burn_id") == burn_id for burn in satellite.maneuver_queue)


def _execute_burn(satellite, burn: dict, burn_time: float) -> None:
    dv_dict = burn.get("deltaV_vector", {})
    dv = np.array([dv_dict.get("x", 0.0), dv_dict.get("y", 0.0), dv_dict.get("z", 0.0)])
    dv_mag = float(np.linalg.norm(dv))
    cost = fuel_consumed(dv_mag, satellite.current_mass)

    satellite.fuel_kg = max(0.0, satellite.fuel_kg - cost)
    satellite.state[3:] += dv
    satellite.last_burn_time = burn_time
    satellite.burn_count += 1
    satellite.total_dv_km_s += dv_mag

    next_status = burn.get("status_after_burn")
    if next_status:
        satellite.status = next_status

    store.maneuver_log.append({
        "satellite_id": satellite.id,
        "burn_id": burn.get("burn_id", ""),
        "time": burn_time,
        "timestamp": datetime.fromtimestamp(burn_time, tz=timezone.utc).isoformat().replace("+00:00", "Z"),
        "dv_km_s": round(dv_mag, 6),
        "fuel_remaining_kg": round(satellite.fuel_kg, 3),
        "reason": burn.get("reason", ""),
        "autonomous": bool(burn.get("autonomous", False)),
    })
    store.log_event(
        kind="maneuver_executed",
        severity="warning" if burn.get("burn_id") == "EVASION_BURN" else "info",
        satellite_id=satellite.id,
        summary=f"{burn.get('burn_id', 'BURN')} executed for {satellite.id}",
        metadata={
            "dv_km_s": round(dv_mag, 6),
            "fuel_remaining_kg": round(satellite.fuel_kg, 3),
        },
        )


def _update_operational_counters(elapsed_s: float) -> None:
    """Track coarse uptime and blackout metrics for each satellite."""
    if elapsed_s <= 0.0:
        return

    gmst = compute_gmst(store.sim_time)
    for satellite in store.satellites.values():
        satellite.mission_elapsed_s += elapsed_s

        drift = float(np.linalg.norm(satellite.state[:3] - satellite.nominal_slot[:3]))
        if drift <= SK_RADIUS:
            satellite.in_slot_elapsed_s += elapsed_s

        visible = visible_stations(satellite.state[:3], ground_stations, gmst)
        if visible:
            satellite.current_contact_station = visible[0]["name"].replace("_", " ")
            if satellite._blackout_start_s is not None:
                satellite.last_blackout_duration_s = max(0.0, store.sim_time - satellite._blackout_start_s)
                satellite._blackout_start_s = None
        else:
            satellite.current_contact_station = "BLACKOUT"
            satellite.blackout_elapsed_s += elapsed_s
            if satellite._blackout_start_s is None:
                satellite._blackout_start_s = store.sim_time - elapsed_s


def _queue_autonomous_recovery(satellite) -> None:
    if satellite.status in ("EOL", "GRAVEYARD"):
        return
    if _has_pending_burn(satellite, "RECOVERY_BURN"):
        return

    earliest = max(store.sim_time + SIGNAL_DELAY, satellite.last_burn_time + COOLDOWN)
    recovery = compute_recovery_burn(satellite.state, satellite.nominal_slot, earliest)
    recovery["autonomous"] = True
    recovery["reason"] = "station_keeping"

    ok, _ = schedule_burn_sequence(
        satellite.id,
        [recovery],
        store,
        require_los=False,
    )
    if ok:
        satellite.status = "RECOVERING"
        store.log_event(
            kind="recovery_queued",
            severity="info",
            satellite_id=satellite.id,
            summary=f"Recovery burn queued for {satellite.id}",
        )


def _queue_graveyard_burn(satellite) -> None:
    if satellite.status in ("EOL", "GRAVEYARD") or _has_pending_burn(satellite, "GRAVEYARD_BURN"):
        return

    earliest = max(store.sim_time + SIGNAL_DELAY, satellite.last_burn_time + COOLDOWN)
    burn = compute_graveyard_burn(satellite.state, store.sim_time, earliest)
    burn["autonomous"] = True
    burn["reason"] = "end_of_life"

    ok, validation = schedule_burn_sequence(
        satellite.id,
        [burn],
        store,
        require_los=False,
        reserve_fraction=0.0,
    )
    if ok:
        satellite.status = "GRAVEYARD"
        store.log_event(
            kind="graveyard_queued",
            severity="warning",
            satellite_id=satellite.id,
            summary=f"Final disposal maneuver queued for {satellite.id}",
        )
    else:
        satellite.status = "EOL"
        store.log_event(
            kind="eol",
            severity="critical",
            satellite_id=satellite.id,
            summary=f"{satellite.id} reached EOL without disposal burn",
            metadata={"reasons": validation["reasons"]},
        )


async def advance_simulation(step_seconds: float) -> SimulateResponse:
    """Shared simulation advancement routine."""
    if step_seconds <= 0:
        ts = datetime.fromtimestamp(store.sim_time, tz=timezone.utc)
        return SimulateResponse(
            status="STEP_COMPLETE",
            new_timestamp=ts.isoformat().replace("+00:00", "Z"),
            collisions_detected=0,
            maneuvers_executed=0,
        )

    t_end = store.sim_time + step_seconds
    current_t = store.sim_time
    collisions = 0
    maneuvers_executed = 0

    pending_burns = []
    for satellite in store.satellites.values():
        for burn in satellite.maneuver_queue:
            burn_time = burn.get("burnTime", 0.0)
            if current_t <= burn_time <= t_end:
                pending_burns.append((burn_time, satellite.id, burn))
    pending_burns.sort(key=lambda item: item[0])

    for burn_time, satellite_id, burn in pending_burns:
        dt = burn_time - current_t
        if dt > 0.0:
            for satellite in store.satellites.values():
                satellite.state = propagate_steps(
                    satellite.state.reshape(1, 6), dt, DEFAULT_DT
                )[0]
            if store.debris_states is not None:
                store.debris_states = propagate_steps(store.debris_states, dt, BULK_DT)
            current_t = burn_time
            store.sim_time = current_t
            _update_operational_counters(dt)

        satellite = store.satellites.get(satellite_id)
        if satellite is None:
            continue

        _execute_burn(satellite, burn, burn_time)
        maneuvers_executed += 1
        satellite.maneuver_queue = [
            queued for queued in satellite.maneuver_queue
            if not (
                queued.get("burn_id") == burn.get("burn_id")
                and queued.get("burnTime") == burn.get("burnTime")
            )
        ]

    remaining = t_end - current_t
    if remaining > 0.0:
        for satellite in store.satellites.values():
            satellite.state = propagate_steps(
                satellite.state.reshape(1, 6), remaining, DEFAULT_DT
            )[0]
        if store.debris_states is not None:
            store.debris_states = propagate_steps(store.debris_states, remaining, BULK_DT)
        store.sim_time = t_end
        _update_operational_counters(remaining)

    store.sim_time = t_end

    if store.debris_states is not None and len(store.satellites) > 0:
        sat_states = store.get_all_satellite_states()
        sat_ids = store.get_satellite_ids()
        for index, satellite_id in enumerate(sat_ids):
            dists = np.linalg.norm(store.debris_states[:, :3] - sat_states[index, :3], axis=1)
            hit_indices = np.where(dists < D_CRIT)[0]
            if len(hit_indices) == 0:
                continue

            collisions += int(len(hit_indices))
            store.collision_log.append({
                "satellite_id": satellite_id,
                "time": t_end,
                "timestamp": datetime.fromtimestamp(t_end, tz=timezone.utc).isoformat().replace("+00:00", "Z"),
                "count": int(len(hit_indices)),
            })
            store.log_event(
                kind="collision",
                severity="critical",
                satellite_id=satellite_id,
                summary=f"Collision threshold breached for {satellite_id}",
                metadata={"count": int(len(hit_indices))},
            )

    if store.debris_states is not None and len(store.satellites) > 0:
        sat_states = store.get_all_satellite_states()
        sat_ids = store.get_satellite_ids()
        cdms = detect_conjunctions(
            sat_ids,
            sat_states,
            store.debris_ids,
            store.debris_states,
            store.sim_time,
        )
        store.cdm_warnings = cdms

        for cdm in cdms:
            if cdm.risk_level != "CRITICAL":
                continue

            satellite = store.satellites.get(cdm.satellite_id)
            if satellite is None or satellite.status in ("EOL", "GRAVEYARD"):
                continue
            if _has_pending_burn(satellite, "EVASION_BURN"):
                continue

            earliest = max(store.sim_time + SIGNAL_DELAY, satellite.last_burn_time + COOLDOWN)
            evasion = compute_evasion_burn(
                satellite.state,
                cdm.tca,
                cdm.relative_position,
                np.zeros(3),
                store.sim_time,
                earliest,
            )
            evasion["autonomous"] = True
            evasion["reason"] = f"critical conjunction with {cdm.debris_id}"

            projected_state = satellite.state.copy()
            projected_state[3:] += np.array([
                evasion["deltaV_vector"]["x"],
                evasion["deltaV_vector"]["y"],
                evasion["deltaV_vector"]["z"],
            ])
            recovery = compute_recovery_burn(projected_state, satellite.nominal_slot, evasion["burnTime"])
            recovery["autonomous"] = True
            recovery["reason"] = "post-evasion recovery"

            ok, validation = schedule_burn_sequence(
                satellite.id,
                [evasion, recovery],
                store,
                require_los=False,
            )
            if ok:
                satellite.status = "EVADING"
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

    for satellite in store.satellites.values():
        if satellite.status in ("EOL", "GRAVEYARD"):
            continue

        drift = float(np.linalg.norm(satellite.state[:3] - satellite.nominal_slot[:3]))
        if drift <= SK_RADIUS and satellite.status == "RECOVERING":
            satellite.status = "NOMINAL"
            store.log_event(
                kind="station_keeping",
                severity="info",
                satellite_id=satellite.id,
                summary=f"{satellite.id} returned to station-keeping box",
                metadata={"drift_km": round(drift, 3)},
            )
        elif drift > SK_RADIUS and satellite.status == "NOMINAL":
            _queue_autonomous_recovery(satellite)

    fuel_threshold = INIT_FUEL * FUEL_EOL_FRACTION
    for satellite in store.satellites.values():
        if satellite.fuel_kg <= fuel_threshold:
            _queue_graveyard_burn(satellite)

    store.record_metrics_snapshot()

    return SimulateResponse(
        status="STEP_COMPLETE",
        new_timestamp=datetime.fromtimestamp(store.sim_time, tz=timezone.utc).isoformat().replace("+00:00", "Z"),
        collisions_detected=int(collisions),
        maneuvers_executed=maneuvers_executed,
    )


@router.post("/api/simulate/step", response_model=SimulateResponse)
async def simulate_step(payload: SimulatePayload) -> SimulateResponse:
    """Advance the simulation clock by `step_seconds`."""
    return await advance_simulation(payload.step_seconds)
