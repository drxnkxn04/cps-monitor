from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, model_validator


class ReadingCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    value: float = Field(..., allow_inf_nan=False)


class ThresholdUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    min_threshold: float = Field(..., allow_inf_nan=False)
    max_threshold: float = Field(..., allow_inf_nan=False)

    @model_validator(mode="after")
    def validate_range(self):
        if self.min_threshold >= self.max_threshold:
            raise ValueError("min_threshold must be less than max_threshold")
        return self


class ReadingOut(BaseModel):
    id: int
    sensor_id: str
    value: float
    status: str
    created_at: datetime


class SensorOut(BaseModel):
    id: str
    name: str
    kind: str
    unit: str
    min_threshold: float
    max_threshold: float
    latest_value: float | None
    latest_status: str
    latest_at: datetime | None


class AlertOut(BaseModel):
    id: int
    sensor_id: str
    reading_id: int
    message: str
    severity: str
    resolved: bool
    created_at: datetime


class SimulationOut(BaseModel):
    running: bool
