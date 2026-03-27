"""Pydantic request and response models for the ACM API."""
from typing import Literal
from pydantic import BaseModel, Field


class Vec3(BaseModel):
    x: float
    y: float
    z: float


class SpaceObject(BaseModel):
    id: str
    type: Literal["SATELLITE", "DEBRIS"]
    r: Vec3
    v: Vec3


class TelemetryPayload(BaseModel):
    timestamp: str
    objects: list[SpaceObject]


class TelemetryResponse(BaseModel):
    status: Literal["ACK"] = "ACK"
    processed_count: int = 0
    active_cdm_warnings: int = 0


class ManeuverStep(BaseModel):
    burn_id: str
    burnTime: str
    deltaV_vector: Vec3


class ManeuverSchedulePayload(BaseModel):
    satelliteId: str
    maneuver_sequence: list[ManeuverStep]


class ManeuverValidation(BaseModel):
    ground_station_los: bool
    sufficient_fuel: bool
    projected_mass_remaining_kg: float


class ManeuverScheduleResponse(BaseModel):
    status: Literal["SCHEDULED", "REJECTED"]
    validation: ManeuverValidation
    rejected_reasons: list[str] = Field(default_factory=list)


class SimulatePayload(BaseModel):
    step_seconds: float


class SimulateResponse(BaseModel):
    status: Literal["STEP_COMPLETE"] = "STEP_COMPLETE"
    new_timestamp: str = ""
    collisions_detected: int = 0
    maneuvers_executed: int = 0


class VisualizationSatellite(BaseModel):
    id: str
    lat: float
    lon: float
    fuel_kg: float
    status: str
    alt_km: float | None = None
    fuel_pct: float | None = None
    pending_maneuvers: int | None = None
    visible_ground_stations: int | None = None


class VisualizationSnapshot(BaseModel):
    timestamp: str
    satellites: list[VisualizationSatellite]
    debris_cloud: list[list[float | str]]
