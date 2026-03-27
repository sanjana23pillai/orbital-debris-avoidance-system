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
