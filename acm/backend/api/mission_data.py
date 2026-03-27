"""Shared data-shaping helpers for the ACM mission-control frontend."""
from __future__ import annotations

from datetime import datetime, timezone
import math
import numpy as np

from backend.comms.ground_stations import visible_stations
from backend.config import DRY_MASS, G0_MS, INIT_FUEL, ISP, SK_RADIUS
from backend.maneuvers.fuel import can_afford_burn
from backend.optimizer.fleet import compute_fleet_score
from backend.physics.frames import compute_gmst, eci_to_geodetic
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
    rel = getattr(cdm, "relative_position", None)
    if rel is None or np.linalg.norm(rel) < 1e-9:
        return "UNKNOWN"
    x, y, z = rel
    axis = np.argmax(np.abs([x, y, z]))
    if axis == 1:
        return "PROGRADE" if y >= 0 else "RETROGRADE"
    if axis == 0:
        return "RADIAL" if x >= 0 else "ANTI-RAD"
    return "NORMAL+" if z >= 0 else "NORMAL-"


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
    drift_km = float(np.linalg.norm(satellite.state[:3] - satellite.nominal_slot[:3]))
    mission_elapsed_s = max(satellite.mission_elapsed_s, 1.0)
    uptime_pct = (satellite.in_slot_elapsed_s / mission_elapsed_s) * 100.0
    next_burn = min((burn.get("burnTime", 0.0) for burn in satellite.maneuver_queue), default=0.0)
    current_speed = float(np.linalg.norm(satellite.state[3:]))
    reserve_fuel = INIT_FUEL * 0.05

    return {
        "id": satellite.id,
        "status": satellite.status,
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
        "current_contact_station": visible[0]["name"].replace("_", " ") if visible else "BLACKOUT",
        "station_keeping_state": "INSIDE BOX" if drift_km <= SK_RADIUS else "OUTSIDE BOX",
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
            after_miss = max(cdm.miss_distance_km, 1.0)
        elif executed:
            action = "EVASION EXECUTED"
            after_miss = max(cdm.miss_distance_km, 1.0)
        elif not can_afford_burn(0.001, satellite.fuel_kg):
            action = "INSUFFICIENT FUEL"
            after_miss = cdm.miss_distance_km
        elif not visible:
            action = "BLIND - NO LOS"
            after_miss = cdm.miss_distance_km
        else:
            action = "MONITORING"
            after_miss = cdm.miss_distance_km

        active.append({
            "satellite_id": cdm.satellite_id,
            "debris_id": cdm.debris_id,
            "tca": iso_timestamp(cdm.tca),
            "time_to_tca_min": round((cdm.tca - store.sim_time) / 60.0, 2),
            "miss_distance_km": round(float(cdm.miss_distance_km), 4),
            "relative_velocity_km_s": round(float(cdm.relative_velocity_km_s), 4),
            "risk_level": cdm.risk_level,
            "approach_direction": _approach_direction(cdm),
            "action_status": action,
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
    nominal_lat, nominal_lon, nominal_alt = eci_to_geodetic(satellite.nominal_slot[:3], gmst)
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
            "eci": [round(float(value), 3) for value in satellite.nominal_slot.tolist()],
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
        "maneuver_history": maneuver_history,
        "active_threats": threats,
        "visibility_windows": windows,
        "ground_tracks": {
            "history": sample_ground_track(satellite.state, store.sim_time, 10800.0, 300.0, -1),
            "predicted": sample_ground_track(satellite.state, store.sim_time, 10800.0, 300.0, 1),
        },
    }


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
                (store.sim_time - min((log.get("time", store.sim_time) for log in store.maneuver_log), default=store.sim_time)) / 3600.0,
                2,
            ),
        },
        "mission_score": score,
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
