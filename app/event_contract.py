"""Contrato de auditoría propuesto, deliberadamente sin datos clínicos ni secretos."""
from datetime import datetime, timezone
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


class AuditEnvelope(BaseModel):
    model_config = ConfigDict(extra="forbid")
    event_id: UUID
    timestamp: datetime
    module: Literal["PAB"] = "PAB"
    user: str = Field(min_length=1, max_length=80)
    event_type: Literal["login.succeeded", "surgery.scheduled", "surgery.status_changed",
                        "surgery.cancelled", "surgery.completed"]
    resource_id: str = Field(min_length=1, max_length=80)
    correlation_id: UUID

    @field_validator("timestamp")
    @classmethod
    def utc_timestamp(cls, value):
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("Se requiere fecha con zona horaria")
        return value.astimezone(timezone.utc)
