"""
FastAPI application for the Autonomous Constellation Manager.
Serves the ACM APIs and the built frontend on port 8000.
"""
import asyncio
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from backend.api import control, demo, maneuver, metrics, satellite_detail, simulate, telemetry, visualization, cdm
from backend.mission_orchestrator import initialize_seeded_demo
from backend.state_store import StateStore

store = StateStore()


async def _mission_clock() -> None:
    """Backend-authoritative mission clock for the official :8000 judge path."""
    from backend.api.simulate import advance_simulation

    while True:
        await asyncio.sleep(0.5)
        now = time.perf_counter()
        elapsed = max(0.0, now - store.last_motion_wallclock_s)
        store.last_motion_wallclock_s = now
        if store.control_state.get("paused", False):
            continue
        speed = max(1, int(store.control_state.get("speed", 1)))
        step_seconds = elapsed * speed
        if step_seconds < 0.05:
            continue
        try:
            await advance_simulation(step_seconds)
        except Exception as exc:  # pragma: no cover - runtime guard
            print(f"[CLOCK] background simulation error: {exc}")


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Seed simulation state and manage the authoritative mission clock."""
    summary = initialize_seeded_demo(store, reason="startup", horizon=21600.0)
    now = time.perf_counter()
    store.wallclock_epoch_s = now
    store.last_motion_wallclock_s = now
    print(
        "[STARTUP] Demo ready: "
        f"{summary['critical_cdms']} CRITICAL, {summary['warning_cdms']} WARNING, "
        f"{summary['queued_evasions']} EVASIONS QUEUED"
    )
    store.background_task = asyncio.create_task(_mission_clock())
    try:
        yield
    finally:
        task = getattr(store, "background_task", None)
        if task is not None:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass


app = FastAPI(
    title="Autonomous Constellation Manager",
    description="NSH 2026 - Orbital Debris Avoidance System",
    default_response_class=JSONResponse,
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:4173",
        "http://127.0.0.1:4173",
        "http://localhost:8000",
        "http://127.0.0.1:8000",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

telemetry.init(store)
maneuver.init(store)
simulate.init(store)
visualization.init(store)
cdm.init(store)
satellite_detail.init(store)
metrics.init(store)
control.init(store)
demo.init(store)

app.include_router(telemetry.router)
app.include_router(maneuver.router)
app.include_router(simulate.router)
app.include_router(visualization.router)
app.include_router(cdm.router)
app.include_router(satellite_detail.router)
app.include_router(metrics.router)
app.include_router(control.router)
app.include_router(demo.router)

try:
    app.mount("/", StaticFiles(directory="frontend/dist", html=True), name="frontend")
except Exception:
    pass
