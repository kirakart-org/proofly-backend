"""Runs Studio generations with credit charging, idempotency and progress events."""

import hashlib
import json
import logging

from fastapi import HTTPException
from sqlalchemy.orm import Session

from ai.design_engine import ai_client
from ai.design_engine.api_schemas import StudioGenerationRequest, StudioGenerationResponse
from ai.design_engine.converter import ConversionError
from ai.design_engine.graph import run_studio_generation
from ai.design_engine.schemas import DesignSpecification
from ai.design_engine.documents import load_draft, replace_draft_from_generation, save_draft
from ai.design_engine.validator import validate_studio_data
from ai.website_builder.services.context_service import build_business_context
from ai.website_builder.services.credit_service import (
    GENERATION_COST,
    deduct_generation_credits,
    get_wallet_balance,
    refund_generation_credits,
)
from ai.website_builder.services.event_service import get_session_events
from ai.website_builder.services.session_generation_service import persist_and_broadcast_event
from ai.website_builder.services.session_service import STUDIO_SESSION_STATUSES
from models import AIWebsiteSession, Business

logger = logging.getLogger(__name__)

STUDIO_KIND = "prooflynk-studio"
RUNNING, COMPLETED, FAILED = STUDIO_SESSION_STATUSES

EVENT_TYPES = ("generation_started", "step_completed", "generation_completed", "generation_failed")

STEP_MESSAGES = {
    "business_analysis": "Analysed your business",
    "website_planner": "Planned the website structure",
    "content_generation": "Wrote and verified the content",
    "prepare_design": "Checked the content",
    "design_director": "Chose a design direction",
    "layout_composer": "Composed the layout",
    "studio_conversion": "Built the Studio document",
    "studio_validation": "Validated the website",
}


def _clip(value: object, limit: int = 240) -> str | None:
    if not isinstance(value, str):
        return None
    text = " ".join(value.split())
    return text[:limit] if text else None


def _step_detail(node: str, output: dict) -> dict:
    """Expose short, real details from a completed generation step."""
    detail: dict = {}
    if node == "business_analysis" and isinstance(output.get("business_analysis"), dict):
        analysis = output["business_analysis"]
        for key in ("business_type", "target_audience", "audience", "summary"):
            text = _clip(analysis.get(key))
            if text:
                detail[key] = text
    elif node == "website_planner" and isinstance(output.get("website_plan"), dict):
        sections = output["website_plan"].get("sections")
        if isinstance(sections, list):
            detail["sections"] = [
                item.get("type") or item.get("kind")
                for item in sections
                if isinstance(item, dict) and (item.get("type") or item.get("kind"))
            ][:12]
    elif node == "content_generation" and isinstance(output.get("generated_content"), dict):
        sections = output["generated_content"].get("sections")
        if isinstance(sections, list):
            detail["section_count"] = len(sections)
    elif node == "design_director" and isinstance(output.get("design_direction"), dict):
        direction = output["design_direction"]
        detail["direction"] = {
            key: direction[key]
            for key in ("archetype", "palette", "typography", "rationale")
            if isinstance(direction.get(key), str) and direction.get(key)
        }
    elif node == "layout_composer" and isinstance(output.get("layout_composition"), dict):
        sections = output["layout_composition"].get("sections")
        if isinstance(sections, list):
            detail["layouts"] = [
                f"{item.get('kind') or item.get('component')}: {item.get('variant')}"
                for item in sections
                if isinstance(item, dict) and item.get("variant")
            ][:12]
    elif node == "studio_conversion" and isinstance(output.get("studio_data"), dict):
        content = output["studio_data"].get("content")
        if isinstance(content, list):
            detail["section_count"] = len(content)
    elif node == "studio_validation":
        detail["validated"] = output.get("studio_status") == "completed"
    return {key: value for key, value in detail.items() if value not in (None, "", [], {})}


def _error(status: int, code: str, message: str, **extra) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code, "message": message, **extra})


def _fingerprint(request: StudioGenerationRequest) -> str:
    return hashlib.sha256(json.dumps(request.model_dump(), sort_keys=True).encode()).hexdigest()


def _reference(user_id: int, key: str) -> str:
    return f"studio-generation:{user_id}:{key}"


def find_generation(db: Session, user_id: int, key: str) -> AIWebsiteSession | None:
    return (
        db.query(AIWebsiteSession)
        .filter(
            AIWebsiteSession.user_id == user_id,
            AIWebsiteSession.status.in_(STUDIO_SESSION_STATUSES),
            AIWebsiteSession.website_json["kind"].as_string() == STUDIO_KIND,
            AIWebsiteSession.website_json["generation_id"].as_string() == key,
        )
        .order_by(AIWebsiteSession.id.desc())
        .first()
    )


def _owned_context(db: Session, user_id: int, business_id: int) -> dict:
    context = build_business_context(db=db, user_id=user_id, business_id=business_id)
    if not context:
        raise _error(404, "BUSINESS_NOT_FOUND", "Business not found.")
    return context["business_context"]


def _validated(studio_data: object, spec: object, context: dict) -> tuple[dict, DesignSpecification]:
    report = validate_studio_data(studio_data, context)
    if not report.is_valid:
        raise ConversionError(report.errors)
    return studio_data, DesignSpecification.model_validate(spec)


def _response(db: Session, session: AIWebsiteSession, context: dict, replayed: bool) -> StudioGenerationResponse:
    record = session.website_json
    data, spec = _validated(record.get("studio_data"), record.get("design_specification"), context)
    return StudioGenerationResponse(
        generation_id=record["generation_id"],
        session_id=session.id,
        business_id=session.business_id,
        ai_mode=record.get("ai_mode", "live"),
        studio_data=data,
        design_specification=spec,
        warnings=record.get("warnings") or [],
        credits_deducted=record.get("credits_deducted", GENERATION_COST),
        wallet=get_wallet_balance(db, session.user_id),
        replayed=replayed,
    )


def _replay(db: Session, user_id: int, session: AIWebsiteSession, request: StudioGenerationRequest, context: dict) -> StudioGenerationResponse:
    record = session.website_json
    if session.business_id != request.business_id or record.get("fingerprint") != _fingerprint(request):
        raise _error(409, "IDEMPOTENCY_CONFLICT", "This request key was already used for a different generation.")
    if session.status == RUNNING:
        raise _error(409, "GENERATION_IN_PROGRESS", "This website is still being generated.")
    if session.status == FAILED:
        raise _error(409, "GENERATION_FAILED", "This generation attempt failed. Start a new attempt.", credits_refunded=bool(record.get("credits_refunded")))
    try:
        return _response(db, session, context, replayed=True)
    except ValueError as exc:
        raise _error(409, "GENERATION_STALE", "Your business details changed since this website was generated. Start a new attempt.") from exc


def _event(db: Session, user_id: int, session_id: int, event_type: str, payload: dict) -> None:
    try:
        persist_and_broadcast_event(db=db, user_id=user_id, session_id=session_id, event_type=event_type, payload=payload)
    except Exception:
        db.rollback()
        logger.warning("Could not record Studio event %s for session %s", event_type, session_id, exc_info=True)


def generate_studio_website(db: Session, user_id: int, request: StudioGenerationRequest, key: str) -> StudioGenerationResponse:
    context = _owned_context(db, user_id, request.business_id)

    existing = find_generation(db, user_id, key)
    if existing is not None:
        return _replay(db, user_id, existing, request, context)

    reference = _reference(user_id, key)
    try:
        deduction = deduct_generation_credits(db=db, user_id=user_id, reference_id=reference)
    except HTTPException as exc:
        if exc.status_code == 404:
            raise _error(400, "INSUFFICIENT_CREDITS", "Not enough AI credits", required_credits=GENERATION_COST, available_credits=0) from exc
        raise
    if deduction.get("already_processed"):
        existing = find_generation(db, user_id, key)
        if existing is not None:
            return _replay(db, user_id, existing, request, context)
        raise _error(409, "GENERATION_IN_PROGRESS", "This generation request was already received.")

    session_id = None
    record = {
        "kind": STUDIO_KIND,
        "generation_id": key,
        "fingerprint": _fingerprint(request),
        "ai_mode": "mock" if ai_client.mock_mode() else "live",
        "credits_deducted": deduction.get("credits_deducted", GENERATION_COST),
    }
    try:
        session = AIWebsiteSession(user_id=user_id, business_id=request.business_id, status=RUNNING, current_step="business_analysis", website_json=record, version=1)
        db.add(session)
        db.commit()
        db.refresh(session)
        session_id = session.id
        _event(db, user_id, session_id, "generation_started", {"step": "business_analysis", "message": "Website generation started"})

        def on_step(node: str, output: dict) -> None:
            try:
                current = db.get(AIWebsiteSession, session_id)
                current.current_step = node
                db.commit()
            except Exception:
                db.rollback()
            payload = {
                "step": node,
                "message": STEP_MESSAGES.get(node, f"{node} completed"),
                "output_fields": list(output),
            }
            detail = _step_detail(node, output)
            if detail:
                payload["detail"] = detail
            _event(db, user_id, session_id, "step_completed", payload)

        state = {
            "user_id": user_id,
            "business_id": request.business_id,
            "business_context": context,
            "design_preferences": request.design_preferences(),
            "generation_status": "initialized",
            "retry_count": 0,
            "validation_errors": [],
        }
        result = run_studio_generation(state, on_step=on_step)
        if result.get("studio_status") != "completed":
            raise RuntimeError("Studio generation did not complete.")
        data, spec = _validated(result.get("studio_data"), result.get("design_specification"), context)

        session = db.get(AIWebsiteSession, session_id)
        session.website_json = {
            **record,
            "studio_data": data,
            "design_specification": spec.model_dump(),
            "warnings": result.get("studio_warnings") or [],
        }
        session.status = COMPLETED
        session.current_step = "completed"
        session.version += 1
        replace_draft_from_generation(db, user_id, request.business_id, data, key, session.id)
        db.commit()
        db.refresh(session)
        response = _response(db, session, context, replayed=False)
    except Exception as exc:
        db.rollback()
        logger.exception("Studio generation %s failed", reference)
        refunded = True
        try:
            refund_generation_credits(db=db, user_id=user_id, reference_id=reference)
        except Exception:
            refunded = False
            logger.critical("Studio credit refund failed for %s", reference, exc_info=True)

        if session_id is not None:
            try:
                session = db.get(AIWebsiteSession, session_id)
                session.status = FAILED
                session.current_step = "failed"
                session.website_json = {**record, "credits_refunded": refunded}
                db.commit()
                _event(db, user_id, session_id, "generation_failed", {"step": "failed", "message": "Website generation failed"})
            except Exception:
                db.rollback()

        if not refunded:
            raise _error(500, "REFUND_UNCONFIRMED", "Generation failed and the credit refund could not be confirmed. Please contact support.") from exc

        wallet = get_wallet_balance(db, user_id)
        if isinstance(exc, ValueError):
            raise _error(422, "GENERATION_INVALID", "The generated website could not be validated. Your credits were refunded.", credits_refunded=True, wallet=wallet) from exc
        raise _error(502, "GENERATION_ERROR", "Website generation failed. Your credits were refunded.", credits_refunded=True, wallet=wallet) from exc

    _event(db, user_id, session_id, "generation_completed", {"step": "completed", "message": "Website generation completed"})
    return response


def latest_studio_website(db: Session, user_id: int, business_id: int) -> dict:
    """Return the canonical Studio draft for an owned business."""
    return load_draft(db, user_id, business_id)


def save_studio_website(
    db: Session,
    user_id: int,
    business_id: int,
    studio_data: object,
    expected_revision: int | None = None,
    schema_version: int | None = None,
) -> dict:
    """Persist an edited Studio document on the owned business without publishing it."""
    return save_draft(db, user_id, business_id, studio_data, expected_revision, schema_version)


def generation_progress(db: Session, user_id: int, key: str, after_event_id: int = 0) -> dict:
    session = find_generation(db, user_id, key)
    if session is None:
        raise _error(404, "GENERATION_NOT_FOUND", "Generation not found.")
    owned = db.query(Business.id).filter(Business.id == session.business_id, Business.user_id == user_id).first()
    if owned is None:
        raise _error(404, "GENERATION_NOT_FOUND", "Generation not found.")
    events = get_session_events(db=db, user_id=user_id, session_id=session.id, after_event_id=after_event_id, limit=100)
    return {
        "generation_id": key,
        "session_id": session.id,
        "business_id": session.business_id,
        "status": session.status.removeprefix("studio_"),
        "current_step": session.current_step,
        "events": [
            {"id": e.id, "event_type": e.event_type, "payload": e.payload or {}}
            for e in events
            if e.event_type in EVENT_TYPES
        ],
    }
