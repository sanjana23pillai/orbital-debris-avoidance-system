"""Sequence validation tests for maneuver scheduling."""
import os
import sys
from datetime import datetime, timezone
import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))

from backend.maneuvers.scheduler import normalize_burn, validate_burn_sequence
from backend.state_store import Satellite


def make_satellite():
    return Satellite(
        id="SAT-TEST",
        state=np.array([6778.137, 0.0, 0.0, 0.0, 7.67, 0.0]),
        fuel_kg=50.0,
        nominal_slot=np.array([6778.137, 0.0, 0.0, 0.0, 7.67, 0.0]),
    )


CURRENT_TIME = datetime(2026, 3, 12, 8, 0, 0, tzinfo=timezone.utc).timestamp()


def test_validate_burn_sequence_catches_cooldown_violation():
    sat = make_satellite()
    burns = [
        normalize_burn("SAT-TEST", {
            "burn_id": "B1",
            "burnTime": "2026-03-12T08:20:00.000Z",
            "deltaV_vector": {"x": 0.0, "y": 0.001, "z": 0.0},
        }),
        normalize_burn("SAT-TEST", {
            "burn_id": "B2",
            "burnTime": "2026-03-12T08:25:00.000Z",
            "deltaV_vector": {"x": 0.0, "y": 0.001, "z": 0.0},
        }),
    ]

    ok, validation = validate_burn_sequence(burns, sat, current_time=CURRENT_TIME, require_los=False)
    assert not ok
    assert any("cooldown violation" in reason for reason in validation["reasons"])


def test_validate_burn_sequence_projects_mass():
    sat = make_satellite()
    burns = [
        normalize_burn("SAT-TEST", {
            "burn_id": "B1",
            "burnTime": "2026-03-12T08:20:00.000Z",
            "deltaV_vector": {"x": 0.0, "y": 0.001, "z": 0.0},
        })
    ]

    ok, validation = validate_burn_sequence(burns, sat, current_time=CURRENT_TIME, require_los=False)
    assert ok
    assert validation["projected_mass_remaining_kg"] < sat.current_mass
