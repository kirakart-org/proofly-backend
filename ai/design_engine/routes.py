"""API for generating Studio websites with the design engine."""

import re

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from sqlalchemy.orm import Session

from ai.design_engine.api_schemas import PROMPT_MAX, PROMPT_MIN, StudioGenerationRequest, StudioGenerationResponse
from ai.design_engine.archetypes import ARCHETYPES
from ai.design_engine.contract import load_contract
from ai.design_engine.schemas import THEME_FIELDS, theme_options
from ai.design_engine.service import STEP_MESSAGES, generate_studio_website, generation_progress
from ai.website_builder.services.credit_service import GENERATION_COST
from database import get_db
from models import User
from security import get_current_user

router = APIRouter(prefix="/api/v1/ai/studio", tags=["AI Studio"])

_KEY_RE = re.compile(r"^[A-Za-z0-9_-]{8,64}$")


def _key(value: str | None) -> str:
    if not value or not _KEY_RE.match(value):
        raise HTTPException(status_code=400, detail={
            "code": "INVALID_IDEMPOTENCY_KEY",
            "message": "Idempotency-Key must be 8 to 64 letters, digits, dashes or underscores.",
        })
    return value


@router.get("/options")
def studio_options(current_user: User = Depends(get_current_user)):
    return {
        "contract_version": load_contract()["version"],
        "credit_cost": GENERATION_COST,
        "prompt": {"min_length": PROMPT_MIN, "max_length": PROMPT_MAX},
        "directions": [{"id": a.name, "label": a.label, "description": a.description} for a in ARCHETYPES.values()],
        "theme": {field: theme_options(field) for field in THEME_FIELDS if field != "accent"},
        "steps": [{"id": step, "message": message} for step, message in STEP_MESSAGES.items()],
    }


@router.post("/generate", response_model=StudioGenerationResponse)
def generate_studio(
    request: StudioGenerationRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
):
    return generate_studio_website(db, current_user.id, request, _key(idempotency_key))


@router.get("/generations/{generation_id}")
def studio_progress(
    generation_id: str,
    after_event_id: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return generation_progress(db, current_user.id, _key(generation_id), after_event_id)
