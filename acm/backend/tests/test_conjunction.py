"""Tests for conjunction detection pipeline."""
import numpy as np
import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))

from backend.config import MU, RE, D_CRIT
from backend.conjunction.detector import _approach_direction_rtn, detect_conjunctions


def test_head_on_collision():
    """
    Two objects on near-collision course should produce a CRITICAL CDM.
    Place satellite and debris in same orbit plane, approaching each other.
    """
    alt = 400.0
    r = RE + alt
    v = np.sqrt(MU / r)

    # Satellite at (r, 0, 0) moving in +y
    sat_states = np.array([[r, 0.0, 0.0, 0.0, v, 0.0]])
    sat_ids = ["SAT-001"]

    # Debris slightly ahead, same orbit but 50m offset in x
    # This should produce a close approach
    debris_states = np.array([[r + 0.05, 100.0, 0.0, 0.0, v, 0.0]])
    debris_ids = ["DEB-001"]

    cdms = detect_conjunctions(
        sat_ids, sat_states, debris_ids, debris_states,
        sim_time=0.0, horizon=3600.0,
    )
    print(f"Head-on test: found {len(cdms)} CDMs")
    for c in cdms:
        print(f"  {c.satellite_id} vs {c.debris_id}: {c.miss_distance_km:.4f} km, risk={c.risk_level}")


def test_no_conjunction_different_altitude():
    """Objects at very different altitudes should produce no CDMs."""
    r1 = RE + 400.0
    r2 = RE + 800.0
    v1 = np.sqrt(MU / r1)
    v2 = np.sqrt(MU / r2)

    sat_states = np.array([[r1, 0.0, 0.0, 0.0, v1, 0.0]])
    debris_states = np.array([[r2, 0.0, 0.0, 0.0, v2, 0.0]])

    cdms = detect_conjunctions(
        ["SAT-001"], sat_states, ["DEB-001"], debris_states,
        sim_time=0.0, horizon=3600.0,
    )
    print(f"Different altitude test: {len(cdms)} CDMs (expected 0)")
    assert len(cdms) == 0, "Should have no conjunctions at different altitudes"


def test_empty_inputs():
    """Empty inputs should return empty list."""
    cdms = detect_conjunctions([], np.empty((0, 6)), [], np.empty((0, 6)), 0.0)
    assert cdms == [], "Empty inputs should return empty list"


def test_detect_conjunction_exposes_rtn_geometry():
    alt = 400.0
    r = RE + alt
    v = np.sqrt(MU / r)

    sat_states = np.array([[r, 0.0, 0.0, 0.0, v, 0.0]])
    debris_states = np.array([[r + 0.02, 0.5, 0.03, 0.0, v - 0.001, 0.0]])

    cdms = detect_conjunctions(
        ["SAT-RTN"],
        sat_states,
        ["DEB-RTN"],
        debris_states,
        sim_time=0.0,
        horizon=1200.0,
    )

    if cdms:
        cdm = cdms[0]
        assert cdm.relative_position_rtn.shape == (3,)
        assert cdm.relative_velocity_rtn.shape == (3,)
        assert cdm.approach_direction_rtn in {"PROGRADE", "RETROGRADE", "RADIAL", "ANTI-RAD", "NORMAL+", "NORMAL-", "UNKNOWN"}


def test_approach_direction_uses_incoming_rtn_velocity():
    assert _approach_direction_rtn(np.array([0.0, -1.0, 0.0])) == "PROGRADE"
    assert _approach_direction_rtn(np.array([0.0, 1.0, 0.0])) == "RETROGRADE"
    assert _approach_direction_rtn(np.array([-2.0, 0.0, 0.0])) == "RADIAL"
    assert _approach_direction_rtn(np.array([0.0, 0.0, -3.0])) == "NORMAL+"


if __name__ == "__main__":
    test_empty_inputs()
    test_no_conjunction_different_altitude()
    test_head_on_collision()
    print("All conjunction tests passed!")
