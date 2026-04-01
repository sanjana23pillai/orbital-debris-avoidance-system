"""
Vectorized RK4 orbital propagator with J2 perturbation.
All inputs/outputs in km and km/s (ECI J2000).
"""
import numpy as np
from backend.config import MU, RE, J2

try:
    from numba import njit
except ImportError:
    def njit(**kwargs):
        """Fallback no-op decorator when numba is unavailable."""
        def wrapper(fn):
            return fn
        return wrapper


@njit(cache=False)
def _acceleration(states: np.ndarray) -> np.ndarray:
    """
    Compute gravitational + J2 acceleration for N objects.

    Args:
        states: (N, 6) array [x, y, z, vx, vy, vz]

    Returns:
        (N, 6) array [vx, vy, vz, ax, ay, az]
    """
    N = states.shape[0]
    derivs = np.zeros_like(states)

    for i in range(N):
        x, y, z = states[i, 0], states[i, 1], states[i, 2]
        vx, vy, vz = states[i, 3], states[i, 4], states[i, 5]

        r_sq = x * x + y * y + z * z
        # Clamp minimum radius to RE + 100 km to prevent singularity
        min_r_sq = (RE + 100.0) ** 2
        if r_sq < min_r_sq:
            r_sq = min_r_sq

        r_mag = np.sqrt(r_sq)
        r3 = r_mag * r_sq   # |r|³
        r5 = r_sq * r3       # |r|⁵

        # Two-body gravity
        mu_r3 = MU / r3
        ax = -mu_r3 * x
        ay = -mu_r3 * y
        az = -mu_r3 * z

        # J2 perturbation
        z_ratio = 5.0 * z * z / r_sq
        j2_factor = 1.5 * J2 * MU * RE * RE / r5
        ax += j2_factor * x * (z_ratio - 1.0)
        ay += j2_factor * y * (z_ratio - 1.0)
        az += j2_factor * z * (z_ratio - 3.0)

        derivs[i, 0] = vx
        derivs[i, 1] = vy
        derivs[i, 2] = vz
        derivs[i, 3] = ax
        derivs[i, 4] = ay
        derivs[i, 5] = az

    return derivs


@njit(cache=False)
def rk4_step(states: np.ndarray, dt: float) -> np.ndarray:
    """Single RK4 step for all objects. states: (N, 6)."""
    k1 = _acceleration(states)
    k2 = _acceleration(states + 0.5 * dt * k1)
    k3 = _acceleration(states + 0.5 * dt * k2)
    k4 = _acceleration(states + dt * k3)
    return states + (dt / 6.0) * (k1 + 2.0 * k2 + 2.0 * k3 + k4)


def propagate_steps(states: np.ndarray, total_time: float, dt: float) -> np.ndarray:
    """Propagate all objects forward by total_time seconds."""
    n_steps = int(total_time / dt)
    for _ in range(n_steps):
        states = rk4_step(states, dt)
    remainder = total_time - n_steps * dt
    if remainder > 0.01:
        states = rk4_step(states, remainder)
    return states


def propagate_with_history(
    states: np.ndarray,
    total_time: float,
    dt: float,
    sample_interval: float,
) -> list[np.ndarray]:
    """
    Propagate and record snapshots at sample_interval.
    Used for conjunction screening and trajectory visualization.
    """
    snapshots = [states.copy()]
    elapsed = 0.0
    next_sample = sample_interval
    while elapsed < total_time:
        step = min(dt, total_time - elapsed)
        states = rk4_step(states, step)
        elapsed += step
        if elapsed >= next_sample - 0.001:
            snapshots.append(states.copy())
            next_sample += sample_interval
    return snapshots
