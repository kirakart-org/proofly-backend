
from sqlalchemy.orm import Session
from sqlalchemy import asc

from models import AIWebsiteMessage, AIWebsiteSession


ALLOWED_ROLES = {"user", "assistant", "system"}


def add_message(
    db: Session,
    user_id: int,
    session_id: int,
    role: str,
    content: str,
    metadata: dict | None = None,
) -> AIWebsiteMessage:
    """
    Save a conversation message to an AI website session.
    Only the owner of the session can add messages.
    """

    if role not in ALLOWED_ROLES:
        raise ValueError("Invalid message role")

    if not content or not content.strip():
        raise ValueError("Message content cannot be empty")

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

    message = AIWebsiteMessage(
        session_id=session_id,
        role=role,
        content=content.strip(),
        message_metadata=metadata,
    )

    try:
        db.add(message)
        db.commit()
        db.refresh(message)
        return message
    except Exception:
        db.rollback()
        raise


def get_session_messages(
    db: Session,
    user_id: int,
    session_id: int,
) -> list[AIWebsiteMessage]:
    """
    Retrieve messages in chronological order.
    """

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
        db.query(AIWebsiteMessage)
        .filter(AIWebsiteMessage.session_id == session_id)
        .order_by(asc(AIWebsiteMessage.id))
        .all()
    )
