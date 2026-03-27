"""
FastAPI application — Autonomous Constellation Manager.
Exposes 4 endpoints on port 8000.
"""
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import JSONResponse
from backend.state_store import StateStore
from backend.api import telemetry, maneuver, simulate, visualization, cdm, satellite_detail, metrics, control

app = FastAPI(
    title="Autonomous Constellation Manager",
    description="NSH 2026 — Orbital Debris Avoidance System",
    default_response_class=JSONResponse,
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

# Global state store
store = StateStore()

# Initialize sub-routers with state store reference
telemetry.init(store)
maneuver.init(store)
simulate.init(store)
visualization.init(store)
cdm.init(store)
satellite_detail.init(store)
metrics.init(store)
control.init(store)

app.include_router(telemetry.router)
app.include_router(maneuver.router)
app.include_router(simulate.router)
app.include_router(visualization.router)
app.include_router(cdm.router)
app.include_router(satellite_detail.router)
app.include_router(metrics.router)
app.include_router(control.router)


@app.on_event("startup")
async def startup_seed():
    """Seed simulation data and run initial conjunction detection on startup."""
    from backend.seed import seed_data
    seed_data(store)

    # Run conjunction detection so CDM warnings populate immediately
    from backend.conjunction.detector import detect_conjunctions
    if store.debris_states is not None and len(store.satellites) > 0:
        sat_states = store.get_all_satellite_states()
        sat_ids = store.get_satellite_ids()
        # Use a shorter horizon (6 hours) for startup speed
        cdms = detect_conjunctions(
            sat_ids, sat_states,
            store.debris_ids, store.debris_states,
            store.sim_time,
            horizon=21600.0,  # 6 hours
        )
        store.cdm_warnings = cdms
        n_crit = sum(1 for c in cdms if c.risk_level == "CRITICAL")
        n_warn = sum(1 for c in cdms if c.risk_level == "WARNING")
        store.log_event(
            kind="startup",
            severity="info",
            summary=f"Startup conjunction scan complete: {n_crit} critical, {n_warn} warning",
        )
        store.record_metrics_snapshot()
        print(f"[STARTUP] Conjunction scan complete: {n_crit} CRITICAL, {n_warn} WARNING")


# Serve frontend static files (must be last — catches all unmatched routes)
try:
    app.mount("/", StaticFiles(directory="frontend/dist", html=True), name="frontend")
except Exception:
    pass  # Frontend not built yet during development
