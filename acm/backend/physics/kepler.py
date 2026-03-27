"""
Orbital element conversions between Keplerian elements and Cartesian state vectors.
"""
import numpy as np
from backend.config import MU


def state_to_keplerian(state: np.ndarray) -> dict:
    """
    Convert Cartesian state [x,y,z,vx,vy,vz] (km, km/s) to Keplerian elements.

    Returns:
        dict with keys: a (km), e, i (rad), raan (rad), argp (rad), nu (rad)
    """
    r_vec = state[:3]
    v_vec = state[3:]
    r = np.linalg.norm(r_vec)
    v = np.linalg.norm(v_vec)

    # Specific angular momentum
    h_vec = np.cross(r_vec, v_vec)
    h = np.linalg.norm(h_vec)

    # Node vector
    k_hat = np.array([0.0, 0.0, 1.0])
    n_vec = np.cross(k_hat, h_vec)
    n = np.linalg.norm(n_vec)

    # Eccentricity vector
    e_vec = ((v**2 - MU / r) * r_vec - np.dot(r_vec, v_vec) * v_vec) / MU
    e = np.linalg.norm(e_vec)

    # Semi-major axis
    energy = v**2 / 2.0 - MU / r
    if abs(energy) < 1e-10:
        a = float('inf')  # parabolic
    else:
        a = -MU / (2.0 * energy)

    # Inclination
    i = np.arccos(np.clip(h_vec[2] / h, -1, 1))

    # RAAN
    if n > 1e-10:
        raan = np.arccos(np.clip(n_vec[0] / n, -1, 1))
        if n_vec[1] < 0:
            raan = 2 * np.pi - raan
    else:
        raan = 0.0

    # Argument of perigee
    if n > 1e-10 and e > 1e-10:
        argp = np.arccos(np.clip(np.dot(n_vec, e_vec) / (n * e), -1, 1))
        if e_vec[2] < 0:
            argp = 2 * np.pi - argp
    else:
        argp = 0.0

    # True anomaly
    if e > 1e-10:
        nu = np.arccos(np.clip(np.dot(e_vec, r_vec) / (e * r), -1, 1))
        if np.dot(r_vec, v_vec) < 0:
            nu = 2 * np.pi - nu
    else:
        nu = 0.0

    return {"a": a, "e": e, "i": i, "raan": raan, "argp": argp, "nu": nu}


def keplerian_to_state(a: float, e: float, i: float,
                       raan: float, argp: float, nu: float) -> np.ndarray:
    """
    Convert Keplerian elements to Cartesian state [x,y,z,vx,vy,vz] in km, km/s.
    All angles in radians.
    """
    p = a * (1 - e**2)  # semi-latus rectum
    r = p / (1 + e * np.cos(nu))

    # Position and velocity in perifocal frame
    r_pf = np.array([r * np.cos(nu), r * np.sin(nu), 0.0])
    v_pf = np.sqrt(MU / p) * np.array([-np.sin(nu), e + np.cos(nu), 0.0])

    # Rotation matrices
    cos_O, sin_O = np.cos(raan), np.sin(raan)
    cos_w, sin_w = np.cos(argp), np.sin(argp)
    cos_i, sin_i = np.cos(i), np.sin(i)

    R = np.array([
        [cos_O * cos_w - sin_O * sin_w * cos_i,
         -cos_O * sin_w - sin_O * cos_w * cos_i,
         sin_O * sin_i],
        [sin_O * cos_w + cos_O * sin_w * cos_i,
         -sin_O * sin_w + cos_O * cos_w * cos_i,
         -cos_O * sin_i],
        [sin_w * sin_i,
         cos_w * sin_i,
         cos_i],
    ])

    r_eci = R @ r_pf
    v_eci = R @ v_pf

    return np.concatenate([r_eci, v_eci])
