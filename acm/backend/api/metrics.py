"""Mission metrics endpoint for judge-facing stats."""
from fastapi import APIRouter

from backend.benchmark import run_benchmarks
from backend.api.mission_data import mission_metrics
from backend.comms.ground_stations import load_ground_stations
from backend.state_store import StateStore

router = APIRouter()
store: StateStore | None = None
ground_stations: list[dict] | None = None


def init(state_store: StateStore) -> None:
    global store, ground_stations
    store = state_store
    ground_stations = load_ground_stations()


@router.get("/api/metrics")
async def get_metrics() -> dict:
    return mission_metrics(store, ground_stations)


@router.get("/api/metrics/benchmark")
async def get_benchmarks() -> dict:
    store.benchmark_cache = run_benchmarks()
    return store.benchmark_cache
