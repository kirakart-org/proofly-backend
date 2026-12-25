"""Read-only Super Admin APIs for customer feedback."""

from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from database import get_db
from models import Feedback, User
from admin.date_filters import date_window, iso
from admin.security import get_current_admin
from admin.models import AdminUser

router = APIRouter(
    prefix="/api/v1/admin",
    tags=["Prooflynk Super Admin - Feedback"],
)


def _apply_date_filter(query, from_date, to_date, timezone_name):
    """Apply an inclusive local-date range as a UTC half-open interval."""
    if from_date is None and to_date is None:
        return query

    start, end, _, _ = date_window(from_date, to_date, timezone_name)
    return query.filter(Feedback.created_at >= start, Feedback.created_at < end)


def _feedback_item(feedback: Feedback, user: User) -> dict:
    return {
        "feedback_id": feedback.id,
        "user_id": user.id,
        "user_name": user.name,
        "user_email": user.email,
        "category": feedback.category,
        "rating": feedback.rating,
        "message": feedback.message,
        # This is the optional contact email supplied with the feedback.
        "email": feedback.email,
        "contact_permission": bool(feedback.contact_permission),
        "created_at": iso(feedback.created_at),
    }


@router.get("/feedback/summary")
def feedback_summary(
    from_date: date | None = None,
    to_date: date | None = None,
    category: Optional[str] = Query(default=None, max_length=50),
    timezone_name: str = "Asia/Kolkata",
    db: Session = Depends(get_db),
    admin: AdminUser = Depends(get_current_admin),
):
    """Return feedback counts, average rating and category/rating distributions."""
    base_query = db.query(Feedback)
    base_query = _apply_date_filter(
        base_query, from_date, to_date, timezone_name
    )
    if category:
        base_query = base_query.filter(Feedback.category == category)

    total_feedback = base_query.count()
    average_rating = base_query.with_entities(
        func.avg(Feedback.rating)
    ).scalar()

    category_rows = (
        base_query.with_entities(
            Feedback.category,
            func.count(Feedback.id),
        )
        .group_by(Feedback.category)
        .all()
    )

    rating_rows = (
        base_query.with_entities(
            Feedback.rating,
            func.count(Feedback.id),
        )
        .filter(Feedback.rating.is_not(None))
        .group_by(Feedback.rating)
        .all()
    )

    rating_distribution = {str(rating): 0 for rating in range(1, 6)}
    for rating, count in rating_rows:
        # Existing schema validates 1–5, but guard against legacy bad data.
        if rating is not None and 1 <= int(rating) <= 5:
            rating_distribution[str(int(rating))] = int(count)

    null_rating_count = (
        base_query.filter(Feedback.rating.is_(None)).count()
    )

    return {
        "total_feedback": int(total_feedback),
        "average_rating": round(float(average_rating), 2)
        if average_rating is not None else None,
        "rating_distribution": rating_distribution,
        "unrated_feedback": int(null_rating_count),
        "category_distribution": {
            str(name): int(count) for name, count in category_rows
        },
        "filters": {
            "from_date": from_date.isoformat() if from_date else None,
            "to_date": to_date.isoformat() if to_date else None,
            "category": category,
            "timezone": timezone_name,
        },
    }


@router.get("/feedback")
def list_feedback(
    q: Optional[str] = Query(default=None, max_length=200),
    category: Optional[str] = Query(default=None, max_length=50),
    rating: Optional[int] = Query(default=None, ge=1, le=5),
    from_date: date | None = None,
    to_date: date | None = None,
    timezone_name: str = "Asia/Kolkata",
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
    admin: AdminUser = Depends(get_current_admin),
):
    """List customer feedback with customer details, filters and pagination."""
    query = db.query(Feedback, User).join(
        User, Feedback.user_id == User.id
    )

    if q and q.strip():
        term = f"%{q.strip()}%"
        query = query.filter(
            or_(
                User.name.ilike(term),
                User.email.ilike(term),
                Feedback.message.ilike(term),
                Feedback.email.ilike(term),
            )
        )

    if category:
        query = query.filter(Feedback.category == category)

    if rating is not None:
        query = query.filter(Feedback.rating == rating)

    query = _apply_date_filter(query, from_date, to_date, timezone_name)

    total = query.count()
    rows = (
        query.order_by(Feedback.created_at.desc(), Feedback.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )

    return {
        "total": int(total),
        "page": page,
        "page_size": page_size,
        "total_pages": (total + page_size - 1) // page_size,
        "items": [_feedback_item(feedback, user) for feedback, user in rows],
    }


@router.get("/feedback/{feedback_id}")
def get_feedback_detail(
    feedback_id: int,
    db: Session = Depends(get_db),
    admin: AdminUser = Depends(get_current_admin),
):
    """Return one feedback record and its associated customer details."""
    row = (
        db.query(Feedback, User)
        .join(User, Feedback.user_id == User.id)
        .filter(Feedback.id == feedback_id)
        .first()
    )
    if row is None:
        raise HTTPException(status_code=404, detail="Feedback not found")

    feedback, user = row
    return _feedback_item(feedback, user)


@router.get("/users/{user_id}/feedback")
def get_user_feedback(
    user_id: int,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
    admin: AdminUser = Depends(get_current_admin),
):
    """Return feedback submitted by one customer, newest first."""
    user = db.query(User).filter(User.id == user_id).first()
    if user is None:
        raise HTTPException(status_code=404, detail="Customer not found")

    query = db.query(Feedback).filter(Feedback.user_id == user_id)
    total = query.count()
    rows = (
        query.order_by(Feedback.created_at.desc(), Feedback.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )

    return {
        "user": {
            "user_id": user.id,
            "user_name": user.name,
            "user_email": user.email,
        },
        "total": int(total),
        "page": page,
        "page_size": page_size,
        "total_pages": (total + page_size - 1) // page_size,
        "items": [
            {
                "feedback_id": item.id,
                "category": item.category,
                "rating": item.rating,
                "message": item.message,
                "email": item.email,
                "contact_permission": bool(item.contact_permission),
                "created_at": iso(item.created_at),
            }
            for item in rows
        ],
    }
