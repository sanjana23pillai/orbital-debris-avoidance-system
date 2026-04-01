"""
Coordinate frame transformations.
ECI = Earth-Centered Inertial (J2000)
RTN = Radial-Transverse-Normal (satellite local)
Geodetic = latitude, longitude, altitude
"""
import numpy as np
from backend.config import RE, EARTH_ROT_RATE


def eci_to_rtn_matrix(r_eci: np.ndarray, v_eci: np.ndarray) -> np.ndarray:
    """
    Compute the 3x3 rotation matrix from ECI to RTN frame.
    R = unit(r), N = unit(r x v), T = N x R
    """
    r_eci = np.asarray(r_eci, dtype=float)
    v_eci = np.asarray(v_eci, dtype=float)
    eps = 1e-9

    r_norm = np.linalg.norm(r_eci)
    if not np.isfinite(r_norm) or r_norm < eps:
        r_hat = np.array([1.0, 0.0, 0.0])
    else:
        r_hat = r_eci / r_norm

    h = np.cross(r_eci, v_eci)
    h_norm = np.linalg.norm(h)
    if not np.isfinite(h_norm) or h_norm < eps:
        reference = np.array([0.0, 0.0, 1.0])
        if abs(np.dot(r_hat, reference)) > 0.95:
            reference = np.array([0.0, 1.0, 0.0])
        h = np.cross(r_hat, reference)
        h_norm = np.linalg.norm(h)
    n_hat = h / max(h_norm, eps)

    t_hat = np.cross(n_hat, r_hat)
    t_norm = np.linalg.norm(t_hat)
    if not np.isfinite(t_norm) or t_norm < eps:
        reference = np.array([0.0, 1.0, 0.0])
        if abs(np.dot(r_hat, reference)) > 0.95:
            reference = np.array([0.0, 0.0, 1.0])
        t_hat = np.cross(reference, r_hat)
        t_norm = np.linalg.norm(t_hat)
    t_hat = t_hat / max(t_norm, eps)

    n_hat = np.cross(r_hat, t_hat)
    n_hat = n_hat / max(np.linalg.norm(n_hat), eps)
    return np.array([r_hat, t_hat, n_hat])  # rows = R, T, N axes


def rtn_to_eci(dv_rtn: np.ndarray, r_eci: np.ndarray, v_eci: np.ndarray) -> np.ndarray:
    """Convert a delta-v vector from RTN to ECI frame."""
    R = eci_to_rtn_matrix(r_eci, v_eci)
    return R.T @ dv_rtn  # transpose to go RTN -> ECI


def eci_to_geodetic(r_eci: np.ndarray, gmst_rad: float) -> tuple[float, float, float]:
    """
    Convert ECI position to geodetic (lat, lon, alt).
    Uses simplified spherical Earth model (sufficient for ground track display).

    Args:
        r_eci: 3-vector ECI position in km
        gmst_rad: Greenwich Mean Sidereal Time in radians

    Returns:
        (latitude_deg, longitude_deg, altitude_km)
    """
    x, y, z = r_eci
    r_mag = np.linalg.norm(r_eci)

    # Rotate to ECEF
    x_ecef = x * np.cos(gmst_rad) + y * np.sin(gmst_rad)
    y_ecef = -x * np.sin(gmst_rad) + y * np.cos(gmst_rad)
    z_ecef = z

    # Geodetic coordinates
    lon = np.degrees(np.arctan2(y_ecef, x_ecef))
    lat = np.degrees(np.arcsin(np.clip(z_ecef / r_mag, -1, 1)))
    alt = r_mag - RE

    return lat, lon, alt


def geodetic_to_eci(
    lat_deg: float, lon_deg: float, alt_km: float, gmst_rad: float
) -> np.ndarray:
    """Convert geodetic coordinates to ECI position vector."""
    lat = np.radians(lat_deg)
    lon = np.radians(lon_deg)
    r = RE + alt_km

    # ECEF position
    x_ecef = r * np.cos(lat) * np.cos(lon)
    y_ecef = r * np.cos(lat) * np.sin(lon)
    z_ecef = r * np.sin(lat)

    # Rotate ECEF to ECI
    x_eci = x_ecef * np.cos(gmst_rad) - y_ecef * np.sin(gmst_rad)
    y_eci = x_ecef * np.sin(gmst_rad) + y_ecef * np.cos(gmst_rad)
    z_eci = z_ecef

    return np.array([x_eci, y_eci, z_eci])


def compute_gmst(timestamp_unix: float) -> float:
    """
    Compute Greenwich Mean Sidereal Time in radians.
    Uses the IAU formula. timestamp_unix = seconds since Unix epoch.
    """
    # Julian Date from Unix timestamp
    jd = timestamp_unix / 86400.0 + 2440587.5
    t_ut1 = (jd - 2451545.0) / 36525.0

    gmst_sec = (
        67310.54841
        + (876600 * 3600 + 8640184.812866) * t_ut1
        + 0.093104 * t_ut1**2
        - 6.2e-6 * t_ut1**3
    )
    gmst_sec = gmst_sec % 86400.0  # seconds of a day
    gmst_rad = gmst_sec * (2 * np.pi / 86400.0)
    return gmst_rad % (2 * np.pi)


def eci_to_geodetic_batch(positions: np.ndarray, gmst_rad: float) -> np.ndarray:
    """
    Batch convert (N, 3) ECI positions to (N, 3) [lat, lon, alt].
    Essential for the visualization snapshot endpoint.
    """
    r_mag = np.linalg.norm(positions, axis=1)

    # Rotate to ECEF
    cos_g = np.cos(gmst_rad)
    sin_g = np.sin(gmst_rad)
    x_ecef = positions[:, 0] * cos_g + positions[:, 1] * sin_g
    y_ecef = -positions[:, 0] * sin_g + positions[:, 1] * cos_g
    z_ecef = positions[:, 2]

    lon = np.degrees(np.arctan2(y_ecef, x_ecef))
    lat = np.degrees(np.arcsin(np.clip(z_ecef / r_mag, -1, 1)))
    alt = r_mag - RE

    return np.column_stack([lat, lon, alt])
