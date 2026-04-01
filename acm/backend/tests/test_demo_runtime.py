"""Deterministic demo/runtime regression tests."""
import os
import sys

from fastapi.testclient import TestClient

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))

from backend.main import app


def test_demo_reset_reseeds_deterministic_judge_scenario():
    with TestClient(app) as client:
        reset = client.post("/api/demo/reset")
        body = reset.json()

        assert reset.status_code == 200
        assert body["status"] == "RESET"
        assert body["summary"]["satellites"] == 55
        assert body["summary"]["debris"] == 10000
        assert body["summary"]["critical_cdms"] >= 1
        assert body["summary"]["queued_evasions"] >= 1


def test_snapshot_contains_rich_mission_control_fields():
    with TestClient(app) as client:
        client.post("/api/demo/reset")
        snapshot = client.get("/api/visualization/snapshot").json()

        assert snapshot["timestamp"].startswith("2026-03-12T08:00:")
        assert len(snapshot["satellites"]) == 55
        assert len(snapshot["debris_cloud"]) == 10000
        assert len(snapshot["active_cdm_warnings"]) >= 1
        assert len(snapshot["queued_maneuvers"]) >= 1
        assert len(snapshot["debris_tracks"]) >= 1

        first_sat = snapshot["satellites"][0]
        assert "maneuver_stage" in first_sat
        assert "contact_state" in first_sat
        assert "queued_maneuvers" in first_sat

        first_cdm = snapshot["active_cdm_warnings"][0]
        assert "before_after_miss_km" in first_cdm
        assert "maneuver_rationale" in first_cdm
        assert "current_contact_state" in first_cdm
        assert "relative_position_rtn" in first_cdm
        assert "verification_status" in first_cdm


def test_demo_reset_restores_seed_after_simulation_step():
    with TestClient(app) as client:
        client.post("/api/demo/reset")
        stepped = client.post("/api/simulate/step", json={"step_seconds": 600})
        assert stepped.status_code == 200
        assert stepped.json()["new_timestamp"] != "2026-03-12T08:00:00Z"

        reset = client.post("/api/demo/reset")
        assert reset.status_code == 200

        snapshot = client.get("/api/visualization/snapshot").json()
        assert snapshot["timestamp"].startswith("2026-03-12T08:00:")
        assert snapshot["stats"]["n_satellites"] == 55
        assert snapshot["stats"]["n_debris"] == 10000


def test_demo_presets_expose_named_scenarios():
    with TestClient(app) as client:
        blackout = client.post("/api/demo/preset/blackout_no_los")
        blackout_snapshot = client.get("/api/visualization/snapshot").json()
        graveyard = client.post("/api/demo/preset/low_fuel_graveyard")
        graveyard_snapshot = client.get("/api/visualization/snapshot").json()

        assert blackout.status_code == 200
        assert blackout.json()["summary"]["preset"] == "blackout_no_los"
        assert blackout_snapshot["scenario"]["preset"] == "blackout_no_los"

        assert graveyard.status_code == 200
        assert graveyard.json()["summary"]["preset"] == "low_fuel_graveyard"
        assert graveyard_snapshot["scenario"]["preset"] == "low_fuel_graveyard"
        assert any(
            sat["status"] in {"GRAVEYARD", "EOL"} or sat["maneuver_stage"] in {"graveyard", "graveyard_queued"}
            for sat in graveyard_snapshot["satellites"]
        )


def test_graveyard_burn_exposes_verified_projection_fields():
    with TestClient(app) as client:
        client.post("/api/demo/preset/low_fuel_graveyard")
        snapshot = client.get("/api/visualization/snapshot").json()

        graveyard_burns = [
            burn
            for sat in snapshot["satellites"]
            for burn in sat.get("queued_maneuvers", [])
            if burn.get("burn_id") == "GRAVEYARD_BURN"
        ]

        assert graveyard_burns
        verification = graveyard_burns[0]["verification"]
        assert "projected_altitude_raise_km" in verification
        assert "target_altitude_raise_km" in verification
        assert isinstance(verification["outcome_verified"], bool)


def test_verified_maneuver_fields_appear_after_execution():
    with TestClient(app) as client:
        client.post("/api/demo/reset")
        client.post("/api/simulate/step", json={"step_seconds": 1200})
        snapshot = client.get("/api/visualization/snapshot").json()
        detail = client.get(f"/api/satellite/{snapshot['satellites'][0]['id']}/detail").json()

        if snapshot["maneuver_log"]:
            last_log = snapshot["maneuver_log"][-1]
            assert "fuel_cost_kg" in last_log
            assert "outcome_verified" in last_log

        assert "contact_window_state" in detail["contact_state"]
