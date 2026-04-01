"""Simulation control endpoint used by the frontend transport controls."""
import time
from fastapi import APIRouter
from pydantic import BaseModel

from backend.api.simulate import advance_simulation
from backend.state_store import StateStore

router = APIRouter()
store: StateStore | None = None


class ControlPayload(BaseModel):
    action: str
    step_seconds: float | None = None
    speed: int | None = None


def init(state_store: StateStore) -> None:
    global store
    store = state_store


@router.post("/api/simulate/control")
async def control_simulation(payload: ControlPayload) -> dict:
    action = payload.action.lower()

    if action == "pause":
        store.control_state["paused"] = True
        store.control_state["last_action"] = "pause"
        store.last_motion_wallclock_s = time.perf_counter()
        return {"status": "PAUSED", "control_state": store.control_state}

    if action == "resume":
        store.control_state["paused"] = False
        if payload.speed:
            store.control_state["speed"] = int(payload.speed)
        store.control_state["last_action"] = "resume"
        store.last_motion_wallclock_s = time.perf_counter()
        return {"status": "RUNNING", "control_state": store.control_state}

    if action == "speed":
        store.control_state["speed"] = int(payload.speed or store.control_state.get("speed", 1))
        store.control_state["last_action"] = "speed"
        store.last_motion_wallclock_s = time.perf_counter()
        return {"status": "SPEED_UPDATED", "control_state": store.control_state}

    if action == "step":
        step_seconds = float(payload.step_seconds or 60.0)
        result = await advance_simulation(step_seconds)
        store.control_state["last_action"] = "step"
        store.last_motion_wallclock_s = time.perf_counter()
        return {
            "status": "STEP_COMPLETE",
            "control_state": store.control_state,
            "result": result.model_dump(),
        }

    return {"status": "UNKNOWN_ACTION", "control_state": store.control_state}
