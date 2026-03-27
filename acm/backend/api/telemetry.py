"""
Telemetry ingestion endpoint.
POST /api/telemetry - parse objects, update state store, return ACK + CDM count.
"""
from fastapi import APIRouter
from backend.models.schemas import TelemetryPayload, TelemetryResponse
from backend.state_store import StateStore
from backend.conjunction.detector import detect_conjunctions

router = APIRouter()
store: StateStore | None = None


def init(state_store: StateStore) -> None:
    global store
    store = state_store


@router.post("/api/telemetry", response_model=TelemetryResponse)
async def receive_telemetry(payload: TelemetryPayload) -> TelemetryResponse:
    """
    Ingest telemetry batch from the grader.

    Expected payload:
        { "timestamp": "ISO8601", "objects": [...] }

    Returns:
        { "status": "ACK", "received_objects": N, "active_cdm_warnings": N }
    """
    timestamp = payload.timestamp
    objects = [obj.model_dump() for obj in payload.objects]

    store.update_from_telemetry(timestamp, objects)

    # Run conjunction detection on updated state
    n_cdms = 0
    if store.debris_states is not None and len(store.satellites) > 0:
        sat_states = store.get_all_satellite_states()
        sat_ids = store.get_satellite_ids()
        cdms = detect_conjunctions(
            sat_ids, sat_states,
            store.debris_ids, store.debris_states,
            store.sim_time,
        )
        store.cdm_warnings = cdms
        n_cdms = len(cdms)

    store.log_event(
        kind="telemetry",
        severity="info",
        summary=f"Ingested {len(objects)} objects at {timestamp}",
        metadata={"processed_count": len(objects), "active_cdm_warnings": n_cdms},
    )
    store.record_metrics_snapshot()

    return TelemetryResponse(
        status="ACK",
        processed_count=len(objects),
        active_cdm_warnings=n_cdms,
    )
