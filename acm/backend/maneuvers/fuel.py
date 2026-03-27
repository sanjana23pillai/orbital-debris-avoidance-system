"""Tsiolkovsky rocket equation and fuel tracking."""
import math
from backend.config import DRY_MASS, G0_MS, INIT_FUEL, ISP


def fuel_consumed(dv_km_s: float, current_mass_kg: float) -> float:
    """
    Compute fuel consumed (kg) for a given delta-v.
    CRITICAL: dv is in km/s, must convert to m/s for Tsiolkovsky.

    Args:
        dv_km_s: delta-v in km/s
        current_mass_kg: total spacecraft mass (dry + fuel) in kg

    Returns:
        Fuel consumed in kg
    """
    dv_m_s = dv_km_s * 1000.0
    return current_mass_kg * (1.0 - math.exp(-dv_m_s / (ISP * G0_MS)))


def can_afford_burn(
    dv_km_s: float,
    sat_fuel_kg: float,
    sat_dry_mass: float = DRY_MASS,
    reserve_fraction: float = 0.05,
) -> bool:
    """Check if satellite has enough fuel for this burn + EOL reserve."""
    current_mass = sat_dry_mass + sat_fuel_kg
    cost = fuel_consumed(dv_km_s, current_mass)
    reserve = INIT_FUEL * reserve_fraction
    return sat_fuel_kg - cost >= reserve
