
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field, ConfigDict


class CreateSessionRequest(BaseModel):
    business_id: int = Field(gt=0)


class SessionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    user_id: int
    business_id: int
    status: str
    current_step: str | None = None
    website_json: dict[str, Any] | None = None
    version: int
    created_at: datetime
    updated_at: datetime


class CreateMessageRequest(BaseModel):
    role: str = Field(pattern="^(user|assistant|system)$")
    content: str = Field(min_length=1, max_length=20000)
    metadata: dict[str, Any] | None = None


class MessageResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    session_id: int
    role: str
    content: str
    message_metadata: dict[str, Any] | None = None
    created_at: datetime


class EventResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    session_id: int
    event_type: str
    payload: dict[str, Any] | None = None
    created_at: datetime
