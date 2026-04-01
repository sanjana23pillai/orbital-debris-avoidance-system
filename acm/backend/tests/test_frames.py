"""Frame transformation regression tests."""
import os
import sys
import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))

from backend.physics.frames import eci_to_rtn_matrix, rtn_to_eci


def test_rtn_matrix_is_orthonormal_for_nominal_orbit():
    r = np.array([6778.137, 0.0, 0.0])
    v = np.array([0.0, 7.67, 1.2])
    rotation = eci_to_rtn_matrix(r, v)

    assert np.all(np.isfinite(rotation))
    assert np.allclose(rotation @ rotation.T, np.eye(3), atol=1e-6)


def test_rtn_matrix_handles_degenerate_geometry_without_nan():
    r = np.array([6778.137, 0.0, 0.0])
    v = np.array([1.0, 0.0, 0.0])
    rotation = eci_to_rtn_matrix(r, v)
    dv_eci = rtn_to_eci(np.array([0.0, 0.001, 0.0]), r, v)

    assert np.all(np.isfinite(rotation))
    assert np.all(np.isfinite(dv_eci))
    assert np.allclose(np.linalg.norm(rotation, axis=1), np.ones(3), atol=1e-6)
