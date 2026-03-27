"""Deep-dive satellite detail endpoint."""
from fastapi import APIRouter, HTTPException

from backend.api.mission_data import satellite_detail
from backend.comms.ground_stations import load_ground_stations
from backend.state_store import StateStore

router = APIRouter()
store: StateStore | None = None
ground_stations: list[dict] | None = None


def init(state_store: StateStore) -> None:
    global store, ground_stations
    store = state_store
    ground_stations = load_ground_stations()


@router.get("/api/satellite/{satellite_id}/detail")
async def get_satellite_detail(satellite_id: str) -> dict:
    detail = satellite_detail(store, satellite_id, ground_stations)
    if detail is None:
        raise HTTPException(status_code=404, detail="Satellite not found")
    return detail
