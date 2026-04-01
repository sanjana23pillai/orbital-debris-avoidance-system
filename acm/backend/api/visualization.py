"""
Visualization snapshot endpoint.
Returns the required NSH payload plus richer mission-control analytics for the UI.
"""
from datetime import datetime, timezone
import time
import numpy as np
from fastapi import APIRouter

from backend.api.mission_data import active_cdms, iso_timestamp, mission_metrics, mission_story, sample_ground_track, satellite_summary, validation_summary
from backend.comms.ground_stations import any_station_visible, load_ground_stations
from backend.config import INIT_FUEL
from backend.optimizer.fleet import compute_fleet_score
from backend.physics.frames import compute_gmst, eci_to_geodetic, eci_to_geodetic_batch
from backend.state_store import StateStore

router = APIRouter()
store: StateStore | None = None
ground_stations: list[dict] | None = None


def init(state_store: StateStore) -> None:
    global store, ground_stations
    store = state_store
    ground_stations = load_ground_stations()


def _iso_timestamp(timestamp_unix: float) -> str:
    if timestamp_unix <= 0:
        return ""
    return datetime.fromtimestamp(timestamp_unix, tz=timezone.utc).isoformat().replace("+00:00", "Z")


@router.get("/api/visualization/snapshot")
async def get_snapshot() -> dict:
    """Return mission state for the frontend visualizer."""
    gmst = compute_gmst(store.sim_time) if store.sim_time > 0 else 0.0

    satellites = []
    ground_tracks = {}
    debris_tracks = {}
    orbital_shell_counts: dict[str, int] = {}
    visible_station_counts = []

    for satellite in store.satellites.values():
        lat, lon, alt = eci_to_geodetic(satellite.state[:3], gmst)
        visible_count = sum(1 for station in ground_stations if any_station_visible(satellite.state[:3], [station], gmst))
        shell = f"{int(round(alt / 50.0) * 50)} km"
        orbital_shell_counts[shell] = orbital_shell_counts.get(shell, 0) + 1
        visible_station_counts.append(visible_count)
        satellites.append(satellite_summary(store, satellite, ground_stations))
        ground_tracks[satellite.id] = {
            "history": sample_ground_track(satellite.state, store.sim_time, 10800.0, 300.0, -1),
            "predicted": sample_ground_track(satellite.state, store.sim_time, 10800.0, 300.0, 1),
        }

    debris_cloud = []
    debris_geo = []
    if store.debris_states is not None and len(store.debris_states) > 0:
        geo = eci_to_geodetic_batch(store.debris_states[:, :3], gmst)
        debris_geo_full = np.round(geo, 4).tolist()
        sample_step = 1
        for index in range(0, len(store.debris_ids), sample_step):
            lat, lon, alt = debris_geo_full[index]
            debris_cloud.append([store.debris_ids[index], lat, lon, alt])
            debris_geo.append([lat, lon, alt])

    cdm_warnings = active_cdms(store, ground_stations)

    if store.debris_states is not None and len(store.debris_ids) > 0:
        debris_index = {debris_id: index for index, debris_id in enumerate(store.debris_ids)}
        tracked_debris_ids = {warning["debris_id"] for warning in cdm_warnings[:24]}
        for debris_id in tracked_debris_ids:
            index = debris_index.get(debris_id)
            if index is None:
                continue
            debris_state = store.debris_states[index]
            debris_tracks[debris_id] = {
                "history": sample_ground_track(debris_state, store.sim_time, 5400.0, 300.0, -1),
                "predicted": sample_ground_track(debris_state, store.sim_time, 5400.0, 300.0, 1),
            }

    mission_score = compute_fleet_score(store.satellites, store.cdm_warnings, store.collision_log)

    status_breakdown: dict[str, int] = {}
    for satellite in store.satellites.values():
        status_breakdown[satellite.status] = status_breakdown.get(satellite.status, 0) + 1

    top_threats = cdm_warnings[:8]

    queued_maneuvers = []
    for satellite in store.satellites.values():
        for burn in satellite.maneuver_queue:
            dv = burn.get("deltaV_vector", {})
            verification = burn.get("verification", {})
            dv_mag = float(np.linalg.norm([
                dv.get("x", 0.0),
                dv.get("y", 0.0),
                dv.get("z", 0.0),
            ]))
            queued_maneuvers.append({
                "satellite_id": satellite.id,
                "burn_id": burn.get("burn_id", ""),
                "burnTime": _iso_timestamp(float(burn.get("burnTime", 0.0))),
                "autonomous": bool(burn.get("autonomous", False)),
                "reason": burn.get("reason", ""),
                "action_status": burn.get("action_status", ""),
                "status_after_burn": burn.get("status_after_burn"),
                "dv_km_s": round(dv_mag, 6),
                "target_debris_id": burn.get("target_debris_id") or burn.get("linked_debris_id"),
                "burn_frame": burn.get("burn_frame", "ECI"),
                "outcome_verified": bool(burn.get("outcome_verified", False) or verification.get("outcome_verified", False)),
                "verification": verification,
            })
    queued_maneuvers.sort(key=lambda item: item["burnTime"])

    ground_station_summary = []
    for station in ground_stations:
        visible_now = sum(
            1
            for satellite in store.satellites.values()
            if any_station_visible(satellite.state[:3], [station], gmst)
        )
        ground_station_summary.append({
            "id": station["id"],
            "name": station["name"],
            "lat": station["lat"],
            "lon": station["lon"],
            "min_elev_deg": station["min_elev_deg"],
            "visible_satellites": visible_now,
        })

    stats = {
        "n_satellites": len(store.satellites),
        "n_debris": len(store.debris_ids),
        "n_collisions": len(store.collision_log),
        "n_cdm_warnings": len(store.cdm_warnings),
        "n_critical": sum(1 for c in store.cdm_warnings if c.risk_level == "CRITICAL"),
        "n_maneuvers_executed": len(store.maneuver_log),
        "avg_fuel_pct": round(
            np.mean([sat.fuel_kg / INIT_FUEL * 100.0 for sat in store.satellites.values()])
            if store.satellites else 0.0,
            1,
        ),
        "status_breakdown": status_breakdown,
        "avg_visible_ground_stations": round(float(np.mean(visible_station_counts)) if visible_station_counts else 0.0, 2),
    }
    metrics = mission_metrics(store, ground_stations)
    story = mission_story(store, ground_stations)

    return {
        "timestamp": _iso_timestamp(store.sim_time),
        "server_timestamp": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "sim_timestamp": _iso_timestamp(store.sim_time),
        "motion_epoch": round(float(time.time()), 3),
        "scenario": store.demo_context,
        "mission_phase": story["phase"],
        "mission_story": story,
        "satellites": satellites,
        "debris_cloud": debris_cloud,
        "debris": debris_geo,
        "cdm_warnings": cdm_warnings,
        "active_cdm_warnings": cdm_warnings,
        "stats": stats,
        "mission_score": mission_score,
        "top_threats": top_threats,
        "queued_maneuvers": queued_maneuvers[:20],
        "maneuver_log": store.maneuver_log[-80:],
        "ground_stations": ground_station_summary,
        "history": store.metrics_history[-60:],
        "event_log": store.event_log[-20:],
        "control_state": store.control_state,
        "metrics": metrics,
        "benchmark_summary": store.benchmark_cache,
        "validation_summary": validation_summary(),
        "ground_tracks": ground_tracks,
        "debris_tracks": debris_tracks,
        "orbital_shells": [
            {"shell": shell, "count": count}
            for shell, count in sorted(
                orbital_shell_counts.items(),
                key=lambda item: int(item[0].split()[0]),
            )
        ],
    }
