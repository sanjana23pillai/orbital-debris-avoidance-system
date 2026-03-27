"""Tests for the RK4+J2 orbital propagator."""
import numpy as np
import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))

from backend.config import MU, RE
from backend.physics.propagator import rk4_step, propagate_steps


def test_circular_orbit_radius_stability():
    """
    A satellite in a circular orbit at 400 km altitude should maintain
    its radius after one period. J2 causes precession (position shift)
    but radius should stay within 1 km.
    """
    alt = 400.0  # km
    r = RE + alt
    v_circ = np.sqrt(MU / r)

    state = np.array([[r, 0.0, 0.0, 0.0, v_circ, 0.0]])
    period = 2 * np.pi * np.sqrt(r**3 / MU)

    final = propagate_steps(state.copy(), period, dt=10.0)

    r_final = np.linalg.norm(final[0, :3])
    r_error = abs(r_final - r)
    print(f"Radius stability test: initial={r:.2f} km, final={r_final:.2f} km, error={r_error:.4f} km")
    assert r_error < 1.0, f"Radius error {r_error:.4f} km exceeds 1 km tolerance"


def test_energy_conservation():
    """Energy drift should be < 0.01% per orbit for J2-perturbed propagation."""
    alt = 500.0
    r = RE + alt
    v_circ = np.sqrt(MU / r)

    state = np.array([[r, 0.0, 0.0, 0.0, v_circ, 0.0]])

    def specific_energy(s):
        r_mag = np.linalg.norm(s[:3])
        v_mag = np.linalg.norm(s[3:])
        return 0.5 * v_mag**2 - MU / r_mag

    e0 = specific_energy(state[0])
    period = 2 * np.pi * np.sqrt(r**3 / MU)
    final = propagate_steps(state, period, dt=10.0)
    e1 = specific_energy(final[0])

    drift_pct = abs((e1 - e0) / e0) * 100
    print(f"Energy conservation test: drift = {drift_pct:.6f}%")
    assert drift_pct < 0.01, f"Energy drift {drift_pct:.6f}% exceeds 0.01%"


def test_propagate_zero_time():
    """Propagating for 0 seconds should return the same state."""
    state = np.array([[7000.0, 0.0, 0.0, 0.0, 7.5, 0.0]])
    result = propagate_steps(state.copy(), 0.0, dt=10.0)
    assert np.allclose(result, state), "Zero-time propagation changed state"


if __name__ == "__main__":
    test_circular_orbit_radius_stability()
    test_energy_conservation()
    test_propagate_zero_time()
    print("All propagator tests passed!")
