"""Shared data-shaping helpers for the ACM mission-control frontend."""
from __future__ import annotations

from datetime import datetime, timezone
import math
import numpy as np

from backend.comms.ground_stations import visible_stations
from backend.config import DRY_MASS, D_CRIT, G0_MS, INIT_FUEL, ISP, SIGNAL_DELAY, COOLDOWN, SK_RADIUS
from backend.mission_orchestrator import has_pending_burn, propagated_nominal_state
from backend.optimizer.fleet import compute_fleet_score
from backend.physics.frames import compute_gmst, eci_to_geodetic, eci_to_rtn_matrix
from backend.physics.kepler import state_to_keplerian
from backend.physics.propagator import rk4_step


def iso_timestamp(value: float) -> str:
    if value <= 0:
        return ""
    return datetime.fromtimestamp(value, tz=timezone.utc).isoformat().replace("+00:00", "Z")


def _period_minutes(a_km: float) -> float:
    if not np.isfinite(a_km) or a_km <= 0:
        return 0.0
    mu = 398600.4418
    return float((2.0 * np.pi * np.sqrt((a_km ** 3) / mu)) / 60.0)


def _available_delta_v_km_s(fuel_kg: float) -> float:
    if fuel_kg <= 0:
        return 0.0
    wet = DRY_MASS + fuel_kg
    return float((ISP * G0_MS * math.log(wet / DRY_MASS)) / 1000.0)


def _reserve_delta_v_km_s(reserve_fuel_kg: float) -> float:
    if reserve_fuel_kg <= 0:
        return 0.0
    wet = DRY_MASS + reserve_fuel_kg
    return float((ISP * G0_MS * math.log(wet / DRY_MASS)) / 1000.0)


def _approach_direction(cdm) -> str:
    return getattr(cdm, "approach_direction_rtn", "UNKNOWN")


def _contact_window_state(satellite_state: np.ndarray, stations: list[dict], sim_time: float) -> dict:
    windows = visibility_windows(satellite_state, stations, sim_time, horizon_s=3600.0, step_s=60.0)
    visible_now = visible_stations(satellite_state[:3], stations, compute_gmst(sim_time))
    if visible_now:
        current = next((window for window in windows if window["start"] <= sim_time <= window["end"]), None)
        end_time = current["end"] if current else sim_time
        return {
            "state": "CONTACT",
            "eta_to_blackout_min": round(max(0.0, end_time - sim_time) / 60.0, 2),
            "eta_to_contact_min": 0.0,
        }
    next_window = windows[0] if windows else None
    return {
        "state": "BLACKOUT",
        "eta_to_blackout_min": 0.0,
        "eta_to_contact_min": round(max(0.0, next_window["start"] - sim_time) / 60.0, 2) if next_window else None,
    }


def _queued_maneuvers(satellite) -> list[dict]:
    burns = []
    for burn in sorted(satellite.maneuver_queue, key=lambda item: item.get("burnTime", 0.0)):
        dv = burn.get("deltaV_vector", {})
        verification = burn.get("verification", {})
        dv_mag = math.sqrt(
            float(dv.get("x", 0.0)) ** 2
            + float(dv.get("y", 0.0)) ** 2
            + float(dv.get("z", 0.0)) ** 2
        )
        burns.append({
            "burn_id": burn.get("burn_id", ""),
            "burn_time": iso_timestamp(float(burn.get("burnTime", 0.0))),
            "dv_km_s": round(dv_mag, 6),
            "reason": burn.get("reason", ""),
            "autonomous": bool(burn.get("autonomous", False)),
            "status_after_burn": burn.get("status_after_burn"),
            "action_status": burn.get("action_status", ""),
            "target_debris_id": burn.get("target_debris_id") or burn.get("linked_debris_id"),
            "burn_frame": burn.get("burn_frame", "ECI"),
            "outcome_verified": bool(burn.get("outcome_verified", False) or verification.get("outcome_verified", False)),
            "fuel_cost_kg": round(float(burn.get("fuel_cost_kg", 0.0)), 6),
            "verification": verification,
        })
    return burns


def _maneuver_stage(satellite) -> str:
    if satellite.status == "EOL":
        return "eol"
    if satellite.status == "GRAVEYARD":
        return "graveyard"
    if has_pending_burn(satellite, "GRAVEYARD_BURN"):
        return "graveyard_queued"
    if has_pending_burn(satellite, "EVASION_BURN"):
        return "evasion_queued"
    if satellite.status == "EVADING":
        return "evading"
    if has_pending_burn(satellite, "RECOVERY_BURN"):
        return "recovery_queued"
    if satellite.status == "RECOVERING":
        return "recovering"
    return "nominal"


def sample_ground_track(state: np.ndarray, sim_time: float, duration_s: float, step_s: float, direction: int) -> list[dict]:
    """Sample a past or future ground track from the current orbital state."""
    gmst_time = sim_time
    working = state.reshape(1, 6).copy()
    samples = []
    n_steps = int(duration_s / step_s)

    for _ in range(n_steps):
        lat, lon, _ = eci_to_geodetic(working[0, :3], compute_gmst(gmst_time))
        samples.append({"lat": round(float(lat), 4), "lon": round(float(lon), 4), "timestamp": iso_timestamp(gmst_time)})
        gmst_time += step_s * direction
        working = rk4_step(working, float(step_s * direction))

    lat, lon, _ = eci_to_geodetic(working[0, :3], compute_gmst(gmst_time))
    samples.append({"lat": round(float(lat), 4), "lon": round(float(lon), 4), "timestamp": iso_timestamp(gmst_time)})

    if direction < 0:
        samples.reverse()
    return samples


def visibility_windows(satellite_state: np.ndarray, stations: list[dict], sim_time: float, horizon_s: float = 7200.0, step_s: float = 60.0) -> list[dict]:
    """Compute successive contact windows for a satellite over a near-term horizon."""
    windows = []
    state = satellite_state.reshape(1, 6).copy()
    active = None

    for index in range(int(horizon_s / step_s) + 1):
        t = sim_time + index * step_s
        visible = visible_stations(state[0, :3], stations, compute_gmst(t))

        if visible and active is None:
            active = {
                "start": t,
                "station": visible[0]["name"].replace("_", " "),
            }
        elif not visible and active is not None:
            active["end"] = t
            active["duration_min"] = round((active["end"] - active["start"]) / 60.0, 1)
            active["start_iso"] = iso_timestamp(active["start"])
            active["end_iso"] = iso_timestamp(active["end"])
            windows.append(active)
            active = None

        state = rk4_step(state, float(step_s))

    if active is not None:
        active["end"] = sim_time + horizon_s
        active["duration_min"] = round((active["end"] - active["start"]) / 60.0, 1)
        active["start_iso"] = iso_timestamp(active["start"])
        active["end_iso"] = iso_timestamp(active["end"])
        windows.append(active)

    return windows[:6]


def satellite_summary(store, satellite, stations: list[dict]) -> dict:
    gmst = compute_gmst(store.sim_time)
    lat, lon, alt = eci_to_geodetic(satellite.state[:3], gmst)
    kep = state_to_keplerian(satellite.state)
    visible = visible_stations(satellite.state[:3], stations, gmst)
    nominal_state = propagated_nominal_state(store, satellite)
    drift_km = float(np.linalg.norm(satellite.state[:3] - nominal_state[:3]))
    mission_elapsed_s = max(satellite.mission_elapsed_s, 1.0)
    uptime_pct = (satellite.in_slot_elapsed_s / mission_elapsed_s) * 100.0
    next_burn = min((burn.get("burnTime", 0.0) for burn in satellite.maneuver_queue), default=0.0)
    current_speed = float(np.linalg.norm(satellite.state[3:]))
    reserve_fuel = INIT_FUEL * 0.05
    queued_maneuvers = _queued_maneuvers(satellite)
    current_contact_station = visible[0]["name"].replace("_", " ") if visible else "BLACKOUT"
    slot_error_eci = satellite.state[:3] - nominal_state[:3]
    slot_error_rtn = eci_to_rtn_matrix(satellite.state[:3], satellite.state[3:]) @ slot_error_eci
    contact_window = _contact_window_state(satellite.state, stations, store.sim_time)
    recovery_eta = min(
        (
            (burn.get("burnTime", store.sim_time) - store.sim_time) / 60.0
            for burn in satellite.maneuver_queue
            if burn.get("burn_id") == "RECOVERY_BURN"
        ),
        default=0.0,
    )

    return {
        "id": satellite.id,
        "status": satellite.status,
        "maneuver_stage": _maneuver_stage(satellite),
        "lat": round(float(lat), 4),
        "lon": round(float(lon), 4),
        "alt_km": round(float(alt), 2),
        "speed_km_s": round(current_speed, 4),
        "fuel_kg": round(float(satellite.fuel_kg), 2),
        "fuel_pct": round(float(satellite.fuel_kg / INIT_FUEL * 100.0), 1),
        "mass_kg": round(float(satellite.current_mass), 2),
        "inclination_deg": round(float(np.degrees(kep["i"])), 2),
        "raan_deg": round(float(np.degrees(kep["raan"])), 2),
        "eccentricity": round(float(kep["e"]), 5),
        "period_min": round(_period_minutes(kep["a"]), 2),
        "semi_major_axis_km": round(float(kep["a"]), 2),
        "drift_km": round(drift_km, 3),
        "uptime_pct": round(uptime_pct, 2),
        "burn_count": satellite.burn_count,
        "last_burn_time": iso_timestamp(satellite.last_burn_time),
        "next_burn_time": iso_timestamp(next_burn),
        "total_dv_km_s": round(float(satellite.total_dv_km_s), 5),
        "available_dv_km_s": round(_available_delta_v_km_s(satellite.fuel_kg), 4),
        "reserve_dv_km_s": round(_reserve_delta_v_km_s(reserve_fuel), 4),
        "active_threat_count": sum(1 for cdm in store.cdm_warnings if cdm.satellite_id == satellite.id),
        "visible_ground_stations": len(visible),
        "contact_state": "CONTACT" if visible else "BLACKOUT",
        "current_contact_station": current_contact_station,
        "current_uplink_station": current_contact_station if visible else "",
        "station_keeping_state": "INSIDE BOX" if drift_km <= SK_RADIUS else "OUTSIDE BOX",
        "queued_maneuvers": queued_maneuvers,
        "maneuver_rationale": queued_maneuvers[0]["reason"] if queued_maneuvers else "",
        "slot_error_vector_rtn": {
            "radial_km": round(float(slot_error_rtn[0]), 4),
            "transverse_km": round(float(slot_error_rtn[1]), 4),
            "normal_km": round(float(slot_error_rtn[2]), 4),
        },
        "recovery_eta_min": round(float(recovery_eta), 2),
        "contact_window_state": contact_window["state"],
        "blackout_eta_min": contact_window["eta_to_blackout_min"],
        "contact_eta_min": contact_window["eta_to_contact_min"],
    }


def active_cdms(store, stations: list[dict]) -> list[dict]:
    gmst = compute_gmst(store.sim_time)
    active = []

    for cdm in store.cdm_warnings:
        satellite = store.satellites.get(cdm.satellite_id)
        if satellite is None:
            continue

        queued_evasion = next(
            (burn for burn in satellite.maneuver_queue if burn.get("burn_id") == "EVASION_BURN"),
            None,
        )
        executed = any(
            log["satellite_id"] == satellite.id and log["burn_id"] == "EVASION_BURN"
            for log in store.maneuver_log
        )
        visible = visible_stations(satellite.state[:3], stations, gmst)
        if queued_evasion:
            action = f"EVASION SCHEDULED @ {iso_timestamp(float(queued_evasion.get('burnTime', 0.0)))[11:19]}"
            after_miss = float(queued_evasion.get("predicted_miss_after_km", max(cdm.miss_distance_km, 1.0)))
            verification_status = "verified_candidate" if queued_evasion.get("outcome_verified") else "scheduled_unverified"
        elif executed:
            action = "EVASION EXECUTED"
            after_miss = max(cdm.miss_distance_km, 1.0)
            verification_status = "executed"
        elif satellite.fuel_kg <= INIT_FUEL * 0.05:
            action = "INSUFFICIENT FUEL"
            after_miss = cdm.miss_distance_km
            verification_status = "unaffordable"
        elif not visible:
            action = "BLIND - NO LOS"
            after_miss = cdm.miss_distance_km
            verification_status = "awaiting_contact"
        else:
            action = "MONITORING"
            after_miss = cdm.miss_distance_km
            verification_status = "monitoring"

        active.append({
            "satellite_id": cdm.satellite_id,
            "debris_id": cdm.debris_id,
            "tca": iso_timestamp(cdm.tca),
            "time_to_tca_min": round((cdm.tca - store.sim_time) / 60.0, 2),
            "miss_distance_km": round(float(cdm.miss_distance_km), 4),
            "relative_velocity_km_s": round(float(cdm.relative_velocity_km_s), 4),
            "risk_level": cdm.risk_level,
            "approach_direction": _approach_direction(cdm),
            "relative_position_rtn": {
                "radial_km": round(float(cdm.relative_position_rtn[0]), 4),
                "transverse_km": round(float(cdm.relative_position_rtn[1]), 4),
                "normal_km": round(float(cdm.relative_position_rtn[2]), 4),
            },
            "relative_velocity_rtn": {
                "radial_km_s": round(float(cdm.relative_velocity_rtn[0]), 5),
                "transverse_km_s": round(float(cdm.relative_velocity_rtn[1]), 5),
                "normal_km_s": round(float(cdm.relative_velocity_rtn[2]), 5),
            },
            "action_status": action,
            "maneuver_stage": _maneuver_stage(satellite),
            "current_contact_state": "CONTACT" if visible else "BLACKOUT",
            "current_uplink_station": visible[0]["name"].replace("_", " ") if visible else "",
            "maneuver_rationale": queued_evasion.get("reason", "") if queued_evasion else "",
            "queued_burn_time": iso_timestamp(float(queued_evasion.get("burnTime", 0.0))) if queued_evasion else "",
            "verification_status": verification_status,
            "reason": queued_evasion.get("reason", "") if queued_evasion else action.lower().replace(" - ", " "),
            "before_after_miss_km": {
                "before": round(float(cdm.miss_distance_km), 4),
                "after": round(float(after_miss), 4),
            },
        })

    active.sort(key=lambda item: (item["risk_level"] != "CRITICAL", item["time_to_tca_min"], item["miss_distance_km"]))
    return active


def satellite_detail(store, satellite_id: str, stations: list[dict]) -> dict | None:
    satellite = store.satellites.get(satellite_id)
    if satellite is None:
        return None

    summary = satellite_summary(store, satellite, stations)
    gmst = compute_gmst(store.sim_time)
    nominal_state = propagated_nominal_state(store, satellite)
    nominal_lat, nominal_lon, nominal_alt = eci_to_geodetic(nominal_state[:3], gmst)
    maneuver_history = [
        log for log in store.maneuver_log if log["satellite_id"] == satellite.id
    ][-10:]
    threats = [cdm for cdm in active_cdms(store, stations) if cdm["satellite_id"] == satellite.id][:6]
    windows = visibility_windows(satellite.state, stations, store.sim_time)

    return {
        "satellite": summary,
        "assigned_slot": {
            "lat": round(float(nominal_lat), 3),
            "lon": round(float(nominal_lon), 3),
            "alt_km": round(float(nominal_alt), 2),
            "eci": [round(float(value), 3) for value in nominal_state.tolist()],
        },
        "state_vector": {
            "x": round(float(satellite.state[0]), 3),
            "y": round(float(satellite.state[1]), 3),
            "z": round(float(satellite.state[2]), 3),
            "vx": round(float(satellite.state[3]), 4),
            "vy": round(float(satellite.state[4]), 4),
            "vz": round(float(satellite.state[5]), 4),
            "radius_km": round(float(np.linalg.norm(satellite.state[:3])), 3),
            "speed_km_s": round(float(np.linalg.norm(satellite.state[3:])), 4),
        },
        "fuel_budget": {
            "initial_kg": INIT_FUEL,
            "remaining_kg": round(float(satellite.fuel_kg), 3),
            "consumed_kg": round(float(INIT_FUEL - satellite.fuel_kg), 3),
            "wet_mass_kg": round(float(satellite.current_mass), 3),
            "total_dv_km_s": round(float(satellite.total_dv_km_s), 5),
            "available_dv_km_s": round(_available_delta_v_km_s(satellite.fuel_kg), 4),
            "eol_reserve_dv_km_s": round(_reserve_delta_v_km_s(INIT_FUEL * 0.05), 4),
        },
        "station_keeping": {
            "drift_km": summary["drift_km"],
            "limit_km": SK_RADIUS,
            "status": summary["station_keeping_state"],
            "uptime_pct": summary["uptime_pct"],
            "blackout_elapsed_min": round(satellite.blackout_elapsed_s / 60.0, 2),
            "last_blackout_duration_min": round(satellite.last_blackout_duration_s / 60.0, 2),
        },
        "contact_state": {
            "state": summary["contact_state"],
            "station": summary["current_contact_station"],
            "uplink_station": summary["current_uplink_station"],
            "contact_window_state": summary["contact_window_state"],
            "blackout_eta_min": summary["blackout_eta_min"],
            "contact_eta_min": summary["contact_eta_min"],
        },
        "queued_maneuvers": summary["queued_maneuvers"],
        "maneuver_history": maneuver_history,
        "active_threats": threats,
        "visibility_windows": windows,
        "ground_tracks": {
            "history": sample_ground_track(satellite.state, store.sim_time, 10800.0, 300.0, -1),
            "predicted": sample_ground_track(satellite.state, store.sim_time, 10800.0, 300.0, 1),
        },
    }


def mission_phase(store) -> str:
    if any(log.get("burn_id") == "GRAVEYARD_BURN" for log in store.maneuver_log):
        return "graveyard_executed"
    if any(log.get("burn_id") == "RECOVERY_BURN" for log in store.maneuver_log):
        return "recovery_executed"
    if any(log.get("burn_id") == "EVASION_BURN" for log in store.maneuver_log):
        return "evasion_executed"
    if any(burn.get("burn_id") == "RECOVERY_BURN" for sat in store.satellites.values() for burn in sat.maneuver_queue):
        return "recovery_queued"
    if any(burn.get("burn_id") == "EVASION_BURN" for sat in store.satellites.values() for burn in sat.maneuver_queue):
        return "evasion_queued"
    if store.cdm_warnings:
        return "threat_detected"
    return "nominal_monitoring"


def mission_story(store, stations: list[dict]) -> dict:
    active = active_cdms(store, stations)
    primary = active[0] if active else None
    last_log = store.maneuver_log[-1] if store.maneuver_log else {}
    selected_sat = store.satellites.get(primary["satellite_id"]) if primary else None
    drift = float(np.linalg.norm(selected_sat.state[:3] - propagated_nominal_state(store, selected_sat)[:3])) if selected_sat else 0.0

    steps = [
        {"id": "threat_detected", "label": "Threat Detected", "done": bool(primary), "description": "The ACM has identified a close debris approach inside the warning corridor."},
        {"id": "evasion_queued", "label": "Evasion Queued", "done": any(burn.get("burn_id") == "EVASION_BURN" for sat in store.satellites.values() for burn in sat.maneuver_queue), "description": "An autonomous avoidance burn has been scheduled with timing and delta-v constraints checked."},
        {"id": "burn_executed", "label": "Burn Executed", "done": any(log.get("burn_id") == "EVASION_BURN" for log in store.maneuver_log), "description": "The satellite has executed an evasion burn and changed its future miss geometry."},
        {"id": "miss_distance_improved", "label": "Miss Improved", "done": bool(primary and primary["before_after_miss_km"]["after"] > primary["before_after_miss_km"]["before"]), "description": "The projected closest-approach distance is larger after the maneuver than before it."},
        {"id": "recovery_queued", "label": "Recovery Queued", "done": any(burn.get("burn_id") == "RECOVERY_BURN" for sat in store.satellites.values() for burn in sat.maneuver_queue) or any(log.get("burn_id") == "RECOVERY_BURN" for log in store.maneuver_log), "description": "A follow-up station-keeping burn is prepared so the payload can return to its assigned slot."},
        {"id": "back_in_slot", "label": "Back In Slot", "done": bool(selected_sat and drift <= SK_RADIUS and selected_sat.status == "NOMINAL"), "description": "The payload is once again inside the 10 km station-keeping box and contributing to uptime."},
    ]

    outcome = {
        "collision_risk_before_km": round(float(primary["before_after_miss_km"]["before"]), 4) if primary else 0.0,
        "collision_risk_after_km": round(float(primary["before_after_miss_km"]["after"]), 4) if primary else 0.0,
        "delta_v_spent_km_s": round(float(sum(log.get("dv_km_s", 0.0) for log in store.maneuver_log)), 5),
        "slot_drift_km": round(drift, 3),
        "time_to_recovery_min": round(
            min(
                (
                    (burn.get("burnTime", store.sim_time) - store.sim_time) / 60.0
                    for sat in store.satellites.values()
                    for burn in sat.maneuver_queue
                    if burn.get("burn_id") == "RECOVERY_BURN"
                ),
                default=0.0,
            ),
            2,
        ),
        "narrative": primary["maneuver_rationale"] if primary and primary["maneuver_rationale"] else last_log.get("reason", ""),
        "primary_satellite_id": primary["satellite_id"] if primary else last_log.get("satellite_id", ""),
        "primary_debris_id": primary["debris_id"] if primary else "",
    }

    return {
        "phase": mission_phase(store),
        "steps": steps,
        "outcome": outcome,
    }


def validation_summary() -> list[dict]:
    return [
        {"label": "Propagation Model", "value": "RK4 + J2", "explanation": "Satellite and debris motion are propagated with J2-perturbed orbital dynamics."},
        {"label": "Conjunction Threshold", "value": f"{D_CRIT:.3f} km", "explanation": "Critical collision risk is defined at 100 meters miss distance."},
        {"label": "LOS Requirement", "value": "Enabled", "explanation": "Ground-station visibility is tracked so blackout periods are explicit in the ACM."},
        {"label": "Signal Latency", "value": f"{SIGNAL_DELAY:.0f} s", "explanation": "The scheduler respects communication delay before a maneuver can occur."},
        {"label": "Cooldown", "value": f"{COOLDOWN:.0f} s", "explanation": "Thruster cooldown is enforced between consecutive burns."},
        {"label": "Fuel Model", "value": "Tsiolkovsky", "explanation": "Fuel depletion is computed from delta-v magnitude and current wet mass."},
        {"label": "Station-Keeping Box", "value": f"{SK_RADIUS:.0f} km", "explanation": "Satellites must return inside the 10 km slot radius to restore uptime."},
    ]


def mission_metrics(store, stations: list[dict]) -> dict:
    total_dv = sum(float(log.get("dv_km_s", 0.0)) for log in store.maneuver_log)
    evasion_count = sum(1 for log in store.maneuver_log if log.get("burn_id") == "EVASION_BURN")
    efficiency = (evasion_count / total_dv) if total_dv > 1e-9 else 0.0
    score = compute_fleet_score(store.satellites, store.cdm_warnings, store.collision_log)

    return {
        "timestamp": iso_timestamp(store.sim_time),
        "control_state": store.control_state,
        "fleet_totals": {
            "satellites": len(store.satellites),
            "debris": len(store.debris_ids),
            "active_cdm_warnings": len(store.cdm_warnings),
            "critical_cdms": sum(1 for c in store.cdm_warnings if c.risk_level == "CRITICAL"),
            "collisions": len(store.collision_log),
            "burns_executed": len(store.maneuver_log),
            "fleet_average_fuel_pct": round(
                float(np.mean([sat.fuel_kg / INIT_FUEL * 100.0 for sat in store.satellites.values()]))
                if store.satellites else 0.0,
                2,
            ),
            "fleet_total_dv_km_s": round(total_dv, 5),
            "efficiency_ratio": round(efficiency, 3),
            "elapsed_simulation_hours": round(
                max(0.0, store.sim_time - (store.sim_start_time or store.sim_time)) / 3600.0,
                2,
            ),
        },
        "mission_score": score,
        "benchmark_summary": store.benchmark_cache,
        "ground_station_visibility": [
            {
                "id": station["id"],
                "name": station["name"].replace("_", " "),
                "visible_satellites": sum(
                    1
                    for satellite in store.satellites.values()
                    if visible_stations(satellite.state[:3], [station], compute_gmst(store.sim_time))
                ),
            }
            for station in stations
        ],
    }
