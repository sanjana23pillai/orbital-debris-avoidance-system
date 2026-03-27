"""Tests for Tsiolkovsky fuel calculations."""
import math
import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))

from backend.maneuvers.fuel import fuel_consumed, can_afford_burn
from backend.config import ISP, G0_MS


def test_fuel_consumed_1ms():
    """
    A 1 m/s burn (0.001 km/s) on 550 kg satellite should consume
    exactly 550 * (1 - exp(-1 / (300 * 9.80665))) = 0.1869 kg.
    """
    dv_km_s = 0.001  # 1 m/s
    mass = 550.0     # kg
    expected = mass * (1.0 - math.exp(-1.0 / (ISP * G0_MS)))
    result = fuel_consumed(dv_km_s, mass)
    print(f"Fuel consumed for 1 m/s burn on 550 kg: {result:.4f} kg (expected {expected:.4f})")
    assert abs(result - expected) < 1e-6, f"Fuel calculation error: {result} != {expected}"


def test_can_afford_burn():
    """Satellite with 50 kg fuel should afford a small burn but not a huge one."""
    assert can_afford_burn(0.001, 50.0), "Should afford 1 m/s burn with 50 kg fuel"
    assert not can_afford_burn(0.015, 3.0), "Should not afford 15 m/s burn with 3 kg fuel"


def test_fuel_consumed_zero():
    """Zero delta-v should consume zero fuel."""
    assert fuel_consumed(0.0, 550.0) == 0.0


if __name__ == "__main__":
    test_fuel_consumed_1ms()
    test_can_afford_burn()
    test_fuel_consumed_zero()
    print("All fuel tests passed!")
