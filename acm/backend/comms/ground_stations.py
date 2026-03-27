"""
Ground station line-of-sight calculation.
A satellite can receive commands only when above the minimum elevation
angle of at least one ground station.
"""
import numpy as np
import csv
from backend.config import RE
from backend.physics.frames import geodetic_to_eci, compute_gmst


def load_ground_stations(filepath: str = "data/ground_stations.csv") -> list[dict]:
    """Load ground station definitions from CSV."""
    stations = []
    with open(filepath) as f:
        reader = csv.DictReader(f)
        for row in reader:
            stations.append({
                "id": row["Station_ID"].strip(),
                "name": row["Station_Name"].strip(),
                "lat": float(row["Latitude"]),
                "lon": float(row["Longitude"]),
                "alt_km": float(row["Elevation_m"]) / 1000.0,
                "min_elev_deg": float(row["Min_Elevation_Angle_deg"]),
            })
    return stations


def has_line_of_sight(sat_eci: np.ndarray, station: dict, gmst_rad: float) -> bool:
    """Check if satellite is above minimum elevation angle from ground station."""
    station_eci = geodetic_to_eci(station["lat"], station["lon"], station["alt_km"], gmst_rad)
    los_vec = sat_eci - station_eci
    los_dist = np.linalg.norm(los_vec)

    if los_dist < 1.0:
        return True

    # Local vertical at station
    station_up = station_eci / np.linalg.norm(station_eci)

    # Elevation angle
    sin_elev = np.dot(los_vec, station_up) / los_dist
    elev_deg = np.degrees(np.arcsin(np.clip(sin_elev, -1, 1)))

    return elev_deg >= station["min_elev_deg"]


def any_station_visible(
    sat_eci: np.ndarray, stations: list[dict], gmst_rad: float
) -> bool:
    """Check if satellite has LOS to ANY ground station."""
    return any(has_line_of_sight(sat_eci, s, gmst_rad) for s in stations)


def visible_stations(
    sat_eci: np.ndarray, stations: list[dict], gmst_rad: float
) -> list[dict]:
    """Return all ground stations currently in line of sight."""
    return [station for station in stations if has_line_of_sight(sat_eci, station, gmst_rad)]


def find_next_visibility_window(
    sat_state: np.ndarray,
    stations: list[dict],
    sim_time: float,
    horizon_s: float = 7200.0,
    step_s: float = 30.0,
) -> tuple[float, float] | None:
    """
    Find the next (start, end) visibility window within horizon.
    Returns None if no window found.
    """
    from backend.physics.propagator import rk4_step

    state = sat_state.reshape(1, 6).copy()
    in_window = False
    window_start = None

    for i in range(int(horizon_s / step_s)):
        t = sim_time + i * step_s
        gmst = compute_gmst(t)
        visible = any_station_visible(state[0, :3], stations, gmst)

        if visible and not in_window:
            window_start = t
            in_window = True
        elif not visible and in_window:
            return (window_start, t)

        state = rk4_step(state, step_s)

    if in_window:
        return (window_start, sim_time + horizon_s)
    return None
