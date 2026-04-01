"""API contract regression tests for the NSH 2026 backend surface."""
import os
import sys

from fastapi.testclient import TestClient

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))

from backend.main import app


def test_telemetry_contract():
    with TestClient(app) as client:
        response = client.post(
            "/api/telemetry",
            json={
                "timestamp": "2026-03-12T08:00:00.000Z",
                "objects": [
                    {
                        "id": "SAT-Contract-01",
                        "type": "SATELLITE",
                        "r": {"x": 6778.137, "y": 0.0, "z": 0.0},
                        "v": {"x": 0.0, "y": 7.67, "z": 0.0},
                    }
                ],
            },
        )
        body = response.json()

        assert response.status_code == 200
        assert body["status"] == "ACK"
        assert "processed_count" in body
        assert "active_cdm_warnings" in body


def test_visualization_snapshot_contract():
    with TestClient(app) as client:
        response = client.get("/api/visualization/snapshot")
        body = response.json()

        assert response.status_code == 200
        assert "timestamp" in body
        assert "satellites" in body
        assert "debris_cloud" in body
        assert "mission_score" in body
        assert "queued_maneuvers" in body
        assert "debris_tracks" in body
        assert "scenario" in body
        assert "mission_story" in body
        assert "validation_summary" in body
        assert "server_timestamp" in body
        assert "motion_epoch" in body


def test_maneuver_schedule_contract():
    with TestClient(app) as client:
        client.post(
            "/api/telemetry",
            json={
                "timestamp": "2026-03-12T08:00:00.000Z",
                "objects": [
                    {
                        "id": "SAT-Contract-02",
                        "type": "SATELLITE",
                        "r": {"x": 6778.137, "y": 0.0, "z": 0.0},
                        "v": {"x": 0.0, "y": 7.67, "z": 0.0},
                    }
                ],
            },
        )

        response = client.post(
            "/api/maneuver/schedule",
            json={
                "satelliteId": "SAT-Contract-02",
                "maneuver_sequence": [
                    {
                        "burn_id": "TEST-BURN",
                        "burnTime": "2026-03-12T08:20:00.000Z",
                        "deltaV_vector": {"x": 0.0, "y": 0.001, "z": 0.0},
                    }
                ],
            },
        )
        body = response.json()

        assert response.status_code == 200
        assert body["status"] in {"SCHEDULED", "REJECTED"}
        assert "validation" in body
        assert "projected_mass_remaining_kg" in body["validation"]


def test_additive_mission_control_endpoints_contract():
    with TestClient(app) as client:
        client.post("/api/demo/reset")
        snapshot = client.get("/api/visualization/snapshot").json()
        satellite_id = snapshot["satellites"][0]["id"]

        cdm_response = client.get("/api/cdm/active")
        detail_response = client.get(f"/api/satellite/{satellite_id}/detail")
        metrics_response = client.get("/api/metrics")
        benchmark_response = client.get("/api/metrics/benchmark")
        preset_response = client.post("/api/demo/preset/recovery_to_slot")
        reset_response = client.post("/api/demo/reset")

        assert cdm_response.status_code == 200
        cdm_body = cdm_response.json()
        assert "items" in cdm_body
        assert "count" in cdm_body

        assert detail_response.status_code == 200
        detail_body = detail_response.json()
        assert "satellite" in detail_body
        assert "state_vector" in detail_body
        assert "queued_maneuvers" in detail_body
        assert "contact_state" in detail_body

        assert metrics_response.status_code == 200
        metrics_body = metrics_response.json()
        assert "fleet_totals" in metrics_body
        assert "mission_score" in metrics_body

        assert benchmark_response.status_code == 200
        benchmark_body = benchmark_response.json()
        assert "results" in benchmark_body

        assert preset_response.status_code == 200
        preset_body = preset_response.json()
        assert preset_body["status"] == "PRESET_LOADED"
        assert "available_presets" in preset_body

        assert reset_response.status_code == 200
        reset_body = reset_response.json()
        assert reset_body["status"] == "RESET"
        assert "summary" in reset_body
