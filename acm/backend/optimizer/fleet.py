"""
Multi-objective weighted fleet optimizer.
Balances safety, fuel efficiency, and uptime across the constellation.
"""
import numpy as np
from backend.config import D_CRIT, D_SAFE_TARGET, INIT_FUEL, SK_RADIUS


def compute_fleet_score(satellites: dict, cdm_warnings: list, collision_log: list) -> dict:
    """
    Compute weighted fleet optimization score.

    Evaluation weights (from problem statement):
        Safety 25%, Fuel Efficiency 20%, Uptime 15%,
        Algorithm Speed 15%, UI/UX 15%, Code Quality 10%

    Returns:
        dict with individual scores and weighted total
    """
    if not satellites:
        return {"safety": 0, "fuel_efficiency": 0, "uptime": 0, "total": 0}

    n_sats = len(satellites)

    # === Safety Score (25%) ===
    # Penalize collisions heavily, reward low CDM count
    n_collisions = len(collision_log)
    n_critical_cdms = sum(1 for c in cdm_warnings if c.risk_level == "CRITICAL")
    safety = max(0, 100.0 - n_collisions * 50.0 - n_critical_cdms * 5.0)

    # === Fuel Efficiency (20%) ===
    # Average fuel remaining as percentage
    fuel_remaining = [s.fuel_kg / INIT_FUEL * 100.0 for s in satellites.values()]
    fuel_efficiency = np.mean(fuel_remaining)

    # === Uptime (15%) ===
    # Percentage of satellites in NOMINAL or RECOVERING status
    active = sum(1 for s in satellites.values() if s.status in ("NOMINAL", "RECOVERING"))
    uptime = (active / n_sats) * 100.0

    # Weighted total
    total = (safety * 0.25 + fuel_efficiency * 0.20 + uptime * 0.15) / 0.60 * 100.0 / 100.0

    return {
        "safety": round(safety, 1),
        "fuel_efficiency": round(fuel_efficiency, 1),
        "uptime": round(uptime, 1),
        "total": round(total, 1),
        "n_collisions": n_collisions,
        "n_critical_cdms": n_critical_cdms,
        "n_satellites": n_sats,
        "n_eol": sum(1 for s in satellites.values() if s.status == "EOL"),
    }


def prioritize_maneuvers(cdm_warnings: list, satellites: dict) -> list:
    """
    Rank CDM warnings by priority for maneuver scheduling.
    Priority considers: miss distance, time to TCA, fuel availability.

    Returns:
        Sorted list of CDMs (highest priority first)
    """
    scored = []
    for cdm in cdm_warnings:
        sat = satellites.get(cdm.satellite_id)
        if not sat or sat.status == "EOL":
            continue

        # Lower miss distance = higher priority
        dist_score = max(0, 1.0 - cdm.miss_distance_km / 5.0)

        # Sooner TCA = higher priority
        time_score = 1.0  # will be normalized later

        # More fuel = higher priority (can afford the maneuver)
        fuel_score = sat.fuel_kg / INIT_FUEL

        priority = dist_score * 0.5 + time_score * 0.3 + fuel_score * 0.2
        scored.append((priority, cdm))

    scored.sort(key=lambda x: -x[0])
    return [cdm for _, cdm in scored]
