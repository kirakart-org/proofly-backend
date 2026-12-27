
from sqlalchemy.orm import Session
from sqlalchemy import desc

from models import AIWebsiteSession, Business

# Experimental Studio generations share this table but stay out of the production builder.
STUDIO_SESSION_STATUSES = ("studio_running", "studio_completed", "studio_failed")


def create_session(
    db: Session,
    user_id: int,
    business_id: int,
) -> AIWebsiteSession:
    """
    Create a new AI website-building session.
    A business can have multiple independent sessions.
    """

    # Verify that the business belongs to the authenticated user.
    business = (
        db.query(Business)
        .filter(
            Business.id == business_id,
            Business.user_id == user_id,
        )
        .first()
    )

    if not business:
        raise ValueError("Business not found or access denied")

    session = AIWebsiteSession(
        user_id=user_id,
        business_id=business_id,
        status="created",
        current_step="initialized",
        website_json=None,
        version=1,
    )

    db.add(session)
    db.commit()
    db.refresh(session)

    return session


def get_session(
    db: Session,
    user_id: int,
    session_id: int,
) -> AIWebsiteSession | None:
    """
    Retrieve a session belonging to the authenticated user.
    """

    return (
        db.query(AIWebsiteSession)
        .filter(
            AIWebsiteSession.id == session_id,
            AIWebsiteSession.user_id == user_id,
            AIWebsiteSession.status.notin_(STUDIO_SESSION_STATUSES),
        )
        .first()
    )


def list_business_sessions(
    db: Session,
    user_id: int,
    business_id: int,
) -> list[AIWebsiteSession]:
    """
    Retrieve all AI sessions for a business.
    """

    return (
        db.query(AIWebsiteSession)
        .filter(
            AIWebsiteSession.user_id == user_id,
            AIWebsiteSession.business_id == business_id,
            AIWebsiteSession.status.notin_(STUDIO_SESSION_STATUSES),
        )
        .order_by(desc(AIWebsiteSession.created_at))
        .all()
    )


def update_session_status(
    db: Session,
    user_id: int,
    session_id: int,
    status: str,
    current_step: str | None = None,
) -> AIWebsiteSession:
    """
    Update the session's workflow status.
    """

    session = get_session(db, user_id, session_id)

    if not session:
        raise ValueError("AI website session not found")

    session.status = status

    if current_step is not None:
        session.current_step = current_step

    db.commit()
    db.refresh(session)

    return session


def save_website_json(
    db: Session,
    user_id: int,
    session_id: int,
    website_json: dict,
) -> AIWebsiteSession:
    """
    Save the validated website JSON to a session.
    """

    session = get_session(db, user_id, session_id)

    if not session:
        raise ValueError("AI website session not found")

    session.website_json = website_json
    session.version += 1
    session.status = "completed"
    session.current_step = "completed"

    db.commit()
    db.refresh(session)

    return session
