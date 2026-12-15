
from sqlalchemy.orm import Session
from sqlalchemy import asc

from models import AIWebsiteEvent, AIWebsiteSession


def add_event(
    db: Session,
    user_id: int,
    session_id: int,
    event_type: str,
    payload: dict | None = None,
) -> AIWebsiteEvent:
    """
    Persist an event for an AI website session.
    Only the session owner can create events.
    """

    if not event_type or not event_type.strip():
        raise ValueError("Event type cannot be empty")

    session = (
        db.query(AIWebsiteSession)
        .filter(
            AIWebsiteSession.id == session_id,
            AIWebsiteSession.user_id == user_id,
        )
        .first()
    )

    if not session:
        raise ValueError("AI website session not found")

    event = AIWebsiteEvent(
        session_id=session_id,
        event_type=event_type.strip(),
        payload=payload,
    )

    try:
        db.add(event)
        db.commit()
        db.refresh(event)
        return event
    except Exception:
        db.rollback()
        raise


def get_session_events(
    db: Session,
    user_id: int,
    session_id: int,
    after_event_id: int = 0,
    limit: int = 100,
) -> list[AIWebsiteEvent]:
    """
    Retrieve events in chronological order.

    after_event_id supports reconnecting clients:
    only events with a greater ID are returned.
    """

    if after_event_id < 0:
        raise ValueError("after_event_id cannot be negative")

    if not 1 <= limit <= 500:
        raise ValueError("Limit must be between 1 and 500")

    session = (
        db.query(AIWebsiteSession)
        .filter(
            AIWebsiteSession.id == session_id,
            AIWebsiteSession.user_id == user_id,
        )
        .first()
    )

    if not session:
        raise ValueError("AI website session not found")

    return (
        db.query(AIWebsiteEvent)
        .filter(
            AIWebsiteEvent.session_id == session_id,
            AIWebsiteEvent.id > after_event_id,
        )
        .order_by(asc(AIWebsiteEvent.id))
        .limit(limit)
        .all()
    )
