"""
Central state store for the simulation.
Maintains satellite dict + debris numpy matrix for dual access patterns.
"""
import asyncio
import time
import numpy as np
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional
from backend.config import DRY_MASS, INIT_FUEL, MAX_EVENT_LOG, MAX_HISTORY_POINTS


@dataclass
class Satellite:
    """Represents a single satellite in the constellation."""

    id: str
    state: np.ndarray              # shape (6,) — [x,y,z,vx,vy,vz] in ECI km, km/s
    fuel_kg: float
    nominal_slot: np.ndarray       # shape (6,) — assigned orbital slot state
    status: str = "NOMINAL"        # NOMINAL | EVADING | RECOVERING | EOL
    last_burn_time: float = -1e9   # unix timestamp of last burn
    maneuver_queue: list = field(default_factory=list)
    burn_count: int = 0
    total_dv_km_s: float = 0.0
    mission_elapsed_s: float = 0.0
    in_slot_elapsed_s: float = 0.0
    blackout_elapsed_s: float = 0.0
    current_contact_station: str = ""
    last_blackout_duration_s: float = 0.0
    _blackout_start_s: float | None = None

    @property
    def current_mass(self) -> float:
        """Total mass = dry mass + remaining fuel."""
        return DRY_MASS + self.fuel_kg


class StateStore:
    """In-memory state store for all simulation objects."""

    def __init__(self) -> None:
        self.sim_start_time: float = 0.0
        self.satellites: dict[str, Satellite] = {}
        self.debris_ids: list[str] = []
        self.debris_states: Optional[np.ndarray] = None  # shape (N, 6)
        self.sim_time: float = 0.0  # current simulation time (unix timestamp)
        self.cdm_warnings: list = []
        self.collision_log: list = []
        self.maneuver_log: list = []
        self.event_log: list[dict] = []
        self.metrics_history: list[dict] = []
        self.control_state: dict = {
            "paused": False,
            "speed": 1,
            "last_action": "init",
        }
        self.demo_context: dict = {
            "preset": "critical_conjunction",
            "title": "Critical Conjunction",
            "description": "Seeded mission with an imminent critical debris encounter.",
        }
        self.benchmark_cache: dict = {}
        self.advance_lock = asyncio.Lock()
        self.background_task = None
        self.wallclock_epoch_s: float = time.perf_counter()
        self.last_motion_wallclock_s: float = self.wallclock_epoch_s

    def reset(self, last_action: str = "reset") -> None:
        """Return the store to a deterministic empty mission state."""
        self.sim_start_time = 0.0
        self.satellites.clear()
        self.debris_ids = []
        self.debris_states = None
        self.sim_time = 0.0
        self.cdm_warnings = []
        self.collision_log = []
        self.maneuver_log = []
        self.event_log = []
        self.metrics_history = []
        self.control_state = {
            "paused": False,
            "speed": 1,
            "last_action": last_action,
        }
        self.demo_context = {
            "preset": "critical_conjunction",
            "title": "Critical Conjunction",
            "description": "Seeded mission with an imminent critical debris encounter.",
        }
        self.benchmark_cache = {}
        now = time.perf_counter()
        self.wallclock_epoch_s = now
        self.last_motion_wallclock_s = now

    def update_from_telemetry(self, timestamp: str, objects: list[dict]) -> None:
        """Ingest telemetry batch. Update both dict and matrix."""
        self.sim_time = datetime.fromisoformat(
            timestamp.replace("Z", "+00:00")
        ).timestamp()
        if self.sim_start_time <= 0.0:
            self.sim_start_time = self.sim_time

        new_debris_states = []
        new_debris_ids = []

        for obj in objects:
            state = np.array([
                obj["r"]["x"], obj["r"]["y"], obj["r"]["z"],
                obj["v"]["x"], obj["v"]["y"], obj["v"]["z"],
            ])

            if obj["type"] == "DEBRIS":
                new_debris_ids.append(obj["id"])
                new_debris_states.append(state)
            else:
                if obj["id"] in self.satellites:
                    self.satellites[obj["id"]].state = state
                else:
                    self.satellites[obj["id"]] = Satellite(
                        id=obj["id"],
                        state=state,
                        fuel_kg=INIT_FUEL,
                        nominal_slot=state.copy(),
                    )

        if new_debris_states:
            new_matrix = np.array(new_debris_states)
            if self.debris_states is None:
                self.debris_states = new_matrix
                self.debris_ids = new_debris_ids
            else:
                existing_set = {did: idx for idx, did in enumerate(self.debris_ids)}
                to_append = []
                for i, did in enumerate(new_debris_ids):
                    if did in existing_set:
                        self.debris_states[existing_set[did]] = new_debris_states[i]
                    else:
                        self.debris_ids.append(did)
                        to_append.append(new_debris_states[i])
                if to_append:
                    self.debris_states = np.vstack(
                        [self.debris_states, np.array(to_append)]
                    )

    def log_event(
        self,
        kind: str,
        summary: str,
        severity: str = "info",
        satellite_id: str | None = None,
        metadata: dict | None = None,
    ) -> None:
        """Append a capped event log entry for mission control views."""
        timestamp = ""
        if self.sim_time > 0:
            timestamp = datetime.fromtimestamp(
                self.sim_time, tz=timezone.utc
            ).isoformat().replace("+00:00", "Z")

        self.event_log.append({
            "timestamp": timestamp,
            "kind": kind,
            "severity": severity,
            "satellite_id": satellite_id,
            "summary": summary,
            "metadata": metadata or {},
        })
        if len(self.event_log) > MAX_EVENT_LOG:
            self.event_log = self.event_log[-MAX_EVENT_LOG:]

    def record_metrics_snapshot(self) -> None:
        """Capture a lightweight time-series point for frontend charts."""
        if self.sim_time <= 0:
            return

        timestamp = datetime.fromtimestamp(
            self.sim_time, tz=timezone.utc
        ).isoformat().replace("+00:00", "Z")

        if self.metrics_history and self.metrics_history[-1]["timestamp"] == timestamp:
            return

        total_sats = len(self.satellites)
        avg_fuel_pct = (
            float(np.mean([sat.fuel_kg / INIT_FUEL * 100.0 for sat in self.satellites.values()]))
            if self.satellites
            else 0.0
        )

        self.metrics_history.append({
            "timestamp": timestamp,
            "satellites": total_sats,
            "debris": len(self.debris_ids),
            "critical": sum(1 for c in self.cdm_warnings if c.risk_level == "CRITICAL"),
            "warnings": len(self.cdm_warnings),
            "fuel_pct": round(avg_fuel_pct, 2),
            "maneuvers": len(self.maneuver_log),
            "collisions": len(self.collision_log),
        })
        if len(self.metrics_history) > MAX_HISTORY_POINTS:
            self.metrics_history = self.metrics_history[-MAX_HISTORY_POINTS:]

    def get_all_satellite_states(self) -> np.ndarray:
        """Return (M, 6) array of satellite states for vectorized operations."""
        if not self.satellites:
            return np.empty((0, 6))
        return np.array([s.state for s in self.satellites.values()])

    def get_satellite_ids(self) -> list[str]:
        """Return ordered list of satellite IDs matching get_all_satellite_states."""
        return list(self.satellites.keys())
