"""
Maneuver scheduling endpoint.
POST /api/maneuver/schedule - validate a maneuver sequence and add it to queue.
"""
from fastapi import APIRouter

from backend.comms.ground_stations import has_line_of_sight, load_ground_stations
from backend.maneuvers.scheduler import schedule_burn_sequence
from backend.models.schemas import (
    ManeuverSchedulePayload,
    ManeuverScheduleResponse,
    ManeuverValidation,
)
from backend.physics.frames import compute_gmst
from backend.state_store import StateStore

router = APIRouter()
store: StateStore | None = None
ground_stations: list[dict] | None = None


def init(state_store: StateStore) -> None:
    global store, ground_stations
    store = state_store
    ground_stations = load_ground_stations()


def _los_checker(projected_state, burn_time: float) -> bool:
    """Check LOS using the projected satellite state at the candidate burn epoch."""
    gmst = compute_gmst(burn_time)
    return any(has_line_of_sight(projected_state[:3], gs, gmst) for gs in ground_stations)


@router.post("/api/maneuver/schedule", response_model=ManeuverScheduleResponse)
async def schedule_maneuver(payload: ManeuverSchedulePayload) -> ManeuverScheduleResponse:
    """
    NSH 2026 contract:
    {
      "satelliteId": "...",
      "maneuver_sequence": [{ "burn_id", "burnTime", "deltaV_vector" }]
    }
    """
    sequence = [burn.model_dump() for burn in payload.maneuver_sequence]
    ok, validation = schedule_burn_sequence(
        payload.satelliteId,
        sequence,
        store,
        los_checker=_los_checker,
        require_los=True,
    )

    if ok:
        store.log_event(
            kind="maneuver_schedule",
            severity="info",
            satellite_id=payload.satelliteId,
            summary=f"Scheduled {len(sequence)} burn(s) for {payload.satelliteId}",
            metadata={"burn_ids": [burn["burn_id"] for burn in sequence]},
        )
    else:
        store.log_event(
            kind="maneuver_schedule",
            severity="warning",
            satellite_id=payload.satelliteId,
            summary=f"Rejected maneuver sequence for {payload.satelliteId}",
            metadata={"reasons": validation["reasons"]},
        )

    return ManeuverScheduleResponse(
        status="SCHEDULED" if ok else "REJECTED",
        validation=ManeuverValidation(
            ground_station_los=validation["ground_station_los"],
            sufficient_fuel=validation["sufficient_fuel"],
            projected_mass_remaining_kg=validation["projected_mass_remaining_kg"],
        ),
        rejected_reasons=validation["reasons"],
    )


@router.post("/api/maneuver/legacy")
async def schedule_legacy(payload: dict) -> dict:
    """
    Backward-compatible endpoint for the earlier internal burn batch shape.
    """
    burns = payload.get("burns", [])
    grouped: dict[str, list[dict]] = {}
    for burn in burns:
        grouped.setdefault(burn.get("satellite_id", ""), []).append(burn)

    scheduled = 0
    rejected = []
    for satellite_id, sequence in grouped.items():
        ok, validation = schedule_burn_sequence(
            satellite_id,
            sequence,
            store,
            los_checker=_los_checker,
            require_los=True,
        )
        if ok:
            scheduled += len(sequence)
        else:
            for burn in sequence:
                rejected.append({
                    "burn_id": burn.get("burn_id", ""),
                    "reason": "; ".join(validation["reasons"]) or "Rejected",
                })

    if scheduled == len(burns):
        status = "SCHEDULED"
    elif scheduled > 0:
        status = "PARTIAL"
    else:
        status = "REJECTED"

    return {"status": status, "scheduled": scheduled, "rejected": rejected}
