"""Canonical Studio draft storage and independent published snapshots."""

from datetime import datetime, timezone

from fastapi import HTTPException
from sqlalchemy.orm import Session

from ai.design_engine.validator import validate_studio_data
from ai.website_builder.services.context_service import build_business_context
from models import AIWebsiteSession, Business, StudioWebsiteDocument

STUDIO_KIND = "prooflynk-studio"
STUDIO_SCHEMA_VERSION = 1
COMPLETED = "studio_completed"


def _error(status: int, code: str, message: str, **extra) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code, "message": message, **extra})


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


def owned_context(db: Session, user_id: int, business_id: int) -> dict:
    context = build_business_context(db=db, user_id=user_id, business_id=business_id)
    if not context:
        raise _error(404, "BUSINESS_NOT_FOUND", "Business not found.")
    return context["business_context"]


def validate_document(
    studio_data: object,
    context: dict,
    schema_version: int | None = None,
) -> dict:
    if schema_version is not None and schema_version != STUDIO_SCHEMA_VERSION:
        raise _error(
            422,
            "STUDIO_SCHEMA_UNSUPPORTED",
            "This Studio document schema version is not supported.",
        )

    if not isinstance(studio_data, dict):
        raise _error(
            422,
            "STUDIO_DOCUMENT_INVALID",
            "studio_data is required.",
        )

    report = validate_studio_data(studio_data, context)

    if not report.is_valid:
        raise _error(
            422,
            "STUDIO_DOCUMENT_INVALID",
            "The Studio website contains invalid properties.",
            errors=[
                {
                    "code": issue.code,
                    "path": issue.path,
                    "message": issue.message,
                }
                for issue in report.errors
            ],
        )

    return studio_data


def get_document(db: Session, business_id: int) -> StudioWebsiteDocument | None:
    return db.query(StudioWebsiteDocument).filter(StudioWebsiteDocument.business_id == business_id).first()


def _latest_session(db: Session, user_id: int, business_id: int) -> AIWebsiteSession | None:
    return (
        db.query(AIWebsiteSession)
        .filter(
            AIWebsiteSession.user_id == user_id,
            AIWebsiteSession.business_id == business_id,
            AIWebsiteSession.status == COMPLETED,
            AIWebsiteSession.website_json["kind"].as_string() == STUDIO_KIND,
        )
        .order_by(AIWebsiteSession.id.desc())
        .first()
    )


def _draft_response(document: StudioWebsiteDocument) -> dict:
    return {
        "exists": True,
        "editor": "studio",
        "business_id": document.business_id,
        "session_id": document.source_session_id,
        "generation_id": document.generation_id,
        "studio_data": document.draft_studio_data,
        "schema_version": document.schema_version,
        "revision": document.draft_revision,
        "version": document.draft_revision,
        "updated_at": _iso(document.draft_updated_at),
        "published": document.published_studio_data is not None,
        "published_revision": document.published_revision,
        "published_at": _iso(document.published_at),
    }


def materialize_session_draft(db: Session, user_id: int, business_id: int, context: dict) -> StudioWebsiteDocument | None:
    """Copy a legacy session draft into the canonical table when no document row exists."""
    existing = get_document(db, business_id)
    if existing is not None:
        return existing
    session = _latest_session(db, user_id, business_id)
    record = session.website_json if session is not None else None
    if session is None or not isinstance(record, dict) or not isinstance(record.get("studio_data"), dict):
        return None
    try:
        studio_data = validate_document(record["studio_data"], context, STUDIO_SCHEMA_VERSION)
    except HTTPException:
        return None
    document = StudioWebsiteDocument(
        business_id=business_id,
        user_id=user_id,
        schema_version=STUDIO_SCHEMA_VERSION,
        draft_studio_data=studio_data,
        draft_revision=max(session.version or 1, 1),
        draft_updated_at=session.updated_at or _now(),
        source_session_id=session.id,
        generation_id=record.get("generation_id") if isinstance(record.get("generation_id"), str) else None,
    )
    db.add(document)
    db.commit()
    db.refresh(document)
    return document


def load_draft(db: Session, user_id: int, business_id: int) -> dict:
    context = owned_context(db, user_id, business_id)
    document = materialize_session_draft(db, user_id, business_id, context)
    if document is None:
        return {"exists": False, "business_id": business_id}
    try:
        validate_document(document.draft_studio_data, context, document.schema_version)
    except HTTPException:
        return {"exists": False, "business_id": business_id, "stale": True}
    return _draft_response(document)


def save_draft(
    db: Session,
    user_id: int,
    business_id: int,
    studio_data: object,
    expected_revision: int | None,
    schema_version: int | None = None,
    generation_id: str | None = None,
    source_session_id: int | None = None,
    commit: bool = True,
) -> dict:
    context = owned_context(db, user_id, business_id)
    data = validate_document(studio_data, context, schema_version if schema_version is not None else STUDIO_SCHEMA_VERSION)
    document = get_document(db, business_id)
    if document is None:
        document = materialize_session_draft(db, user_id, business_id, context)
    if document is None:
        if expected_revision not in (None, 0):
            raise _error(409, "STUDIO_REVISION_CONFLICT", "The Studio draft changed before this save.", revision=0)
        document = StudioWebsiteDocument(
            business_id=business_id,
            user_id=user_id,
            schema_version=STUDIO_SCHEMA_VERSION,
            draft_studio_data=data,
            draft_revision=1,
            draft_updated_at=_now(),
            source_session_id=source_session_id,
            generation_id=generation_id,
        )
        db.add(document)
    else:
        if expected_revision is None:
            raise _error(
                409,
                "STUDIO_REVISION_REQUIRED",
                "expected_revision is required to save an existing Studio draft.",
                revision=document.draft_revision,
            )
        if expected_revision != document.draft_revision:
            raise _error(
                409,
                "STUDIO_REVISION_CONFLICT",
                "The Studio draft changed before this save.",
                revision=document.draft_revision,
            )
        document.draft_studio_data = data
        document.schema_version = STUDIO_SCHEMA_VERSION
        document.draft_revision += 1
        document.draft_updated_at = _now()
        document.user_id = user_id
        if generation_id:
            document.generation_id = generation_id
        if source_session_id:
            document.source_session_id = source_session_id
    if commit:
        db.commit()
        db.refresh(document)
    else:
        db.flush()
    return _draft_response(document)


def replace_draft_from_generation(
    db: Session,
    user_id: int,
    business_id: int,
    studio_data: dict,
    generation_id: str,
    source_session_id: int,
) -> StudioWebsiteDocument:
    """Store a completed generation as the canonical draft without touching the published snapshot."""
    context = owned_context(db, user_id, business_id)
    data = validate_document(studio_data, context, STUDIO_SCHEMA_VERSION)
    document = get_document(db, business_id)
    if document is None:
        document = StudioWebsiteDocument(
            business_id=business_id,
            user_id=user_id,
            schema_version=STUDIO_SCHEMA_VERSION,
            draft_studio_data=data,
            draft_revision=1,
            draft_updated_at=_now(),
            source_session_id=source_session_id,
            generation_id=generation_id,
        )
        db.add(document)
    else:
        document.draft_studio_data = data
        document.schema_version = STUDIO_SCHEMA_VERSION
        document.draft_revision += 1
        document.draft_updated_at = _now()
        document.source_session_id = source_session_id
        document.generation_id = generation_id
        document.user_id = user_id
    db.flush()
    return document


def publish_draft(db: Session, user_id: int, business_id: int, expected_revision: int | None = None) -> dict:
    """Copy the current draft into the published snapshot. Does not change Business.is_published."""
    context = owned_context(db, user_id, business_id)
    document = materialize_session_draft(db, user_id, business_id, context)
    if document is None:
        raise _error(404, "STUDIO_DRAFT_NOT_FOUND", "No Studio draft is saved for this business.")
    if expected_revision is not None and expected_revision != document.draft_revision:
        raise _error(409, "STUDIO_REVISION_CONFLICT", "The Studio draft changed before publish.", revision=document.draft_revision)
    try:
        snapshot = validate_document(document.draft_studio_data, context, document.schema_version)
        document.published_studio_data = snapshot
        document.published_schema_version = document.schema_version
        document.published_revision = document.draft_revision
        document.published_at = _now()
        document.published_by_user_id = user_id
        db.commit()
        db.refresh(document)
    except HTTPException:
        db.rollback()
        raise
    except Exception as exc:
        db.rollback()
        raise _error(500, "STUDIO_PUBLISH_FAILED", "The published Studio snapshot was not changed.") from exc
    business = db.query(Business).filter(Business.id == business_id).one()
    return {
        "exists": True,
        "business_id": business_id,
        "studio_data": document.published_studio_data,
        "schema_version": document.published_schema_version,
        "revision": document.published_revision,
        "published_at": _iso(document.published_at),
        "published_by_user_id": document.published_by_user_id,
        "is_published": business.is_published,
    }


def load_published(db: Session, user_id: int, business_id: int) -> dict:
    owned_context(db, user_id, business_id)
    document = get_document(db, business_id)
    if document is None or document.published_studio_data is None:
        return {"exists": False, "business_id": business_id}
    return {
        "exists": True,
        "business_id": business_id,
        "studio_data": document.published_studio_data,
        "schema_version": document.published_schema_version,
        "revision": document.published_revision,
        "published_at": _iso(document.published_at),
        "published_by_user_id": document.published_by_user_id,
    }


def _root_text(studio_data: dict, key: str) -> str:
    root = studio_data.get("root")
    props = root.get("props") if isinstance(root, dict) else None
    value = props.get(key) if isinstance(props, dict) else None
    return value.strip() if isinstance(value, str) else ""


def published_business(db: Session, username: str) -> Business:
    business = (
        db.query(Business)
        .filter(Business.username == username, Business.is_published == True)
        .first()
    )
    if not business:
        raise HTTPException(status_code=404, detail="Page not found")
    return business


def load_public_studio(db: Session, business: Business) -> dict:
    """Return only a validated published Studio snapshot. Draft data is never included."""
    empty = {"exists": False, "username": business.username, "business_id": business.id}
    document = get_document(db, business.id)
    if document is None or document.published_studio_data is None:
        return empty
    if document.published_schema_version != STUDIO_SCHEMA_VERSION:
        return {**empty, "invalid": True}
    context = build_business_context(db=db, user_id=business.user_id, business_id=business.id)
    if not context:
        return {**empty, "invalid": True}
    try:
        studio_data = validate_document(
            document.published_studio_data,
            context["business_context"],
            document.published_schema_version,
        )
    except HTTPException:
        return {**empty, "invalid": True}
    return {
        "exists": True,
        "username": business.username,
        "business_id": business.id,
        "title": _root_text(studio_data, "title") or business.name,
        "description": _root_text(studio_data, "description"),
        "schema_version": document.published_schema_version,
        "revision": document.published_revision,
        "published_at": _iso(document.published_at),
        "studio_data": studio_data,
    }
