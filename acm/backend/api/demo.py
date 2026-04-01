"""Demo utility endpoints for deterministic judge-facing runs."""
from fastapi import APIRouter

from backend.mission_orchestrator import PRESET_METADATA, initialize_seeded_demo, load_demo_preset
from backend.state_store import StateStore

router = APIRouter()
store: StateStore | None = None


def init(state_store: StateStore) -> None:
    global store
    store = state_store


@router.post("/api/demo/reset")
async def demo_reset() -> dict:
    """Reset the mission to the seeded demo scenario used for judging."""
    summary = initialize_seeded_demo(store, reason="demo_reset")
    return {
        "status": "RESET",
        "summary": summary,
        "control_state": store.control_state,
    }


@router.post("/api/demo/preset/{preset_name}")
async def demo_preset(preset_name: str) -> dict:
    """Load a named judge-facing demo preset."""
    summary = await load_demo_preset(store, preset_name)
    return {
        "status": "PRESET_LOADED",
        "summary": summary,
        "available_presets": list(PRESET_METADATA.keys()),
        "control_state": store.control_state,
    }
