"""Active conjunction data message endpoint."""
from fastapi import APIRouter

from backend.api.mission_data import active_cdms
from backend.comms.ground_stations import load_ground_stations
from backend.state_store import StateStore

router = APIRouter()
store: StateStore | None = None
ground_stations: list[dict] | None = None


def init(state_store: StateStore) -> None:
    global store, ground_stations
    store = state_store
    ground_stations = load_ground_stations()


@router.get("/api/cdm/active")
async def get_active_cdms() -> dict:
    return {
        "timestamp": store.sim_time,
        "count": len(store.cdm_warnings),
        "items": active_cdms(store, ground_stations),
    }
