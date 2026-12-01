
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from sqlalchemy.exc import SQLAlchemyError
from auth_routes import get_current_user
from database import get_db
from models import Feedback
from schemas import FeedbackCreate, FeedbackResponse
from models import User

router = APIRouter(
    prefix="/api/v1/feedback",
    tags=["Feedback"],
)


@router.post(
    "",
    status_code=201,
    response_model=FeedbackResponse,
)
@router.post("", status_code=201)
def create_feedback(
    data: FeedbackCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    feedback = Feedback(
        user_id=current_user.id,
        category=data.category,
        rating=data.rating,
        message=data.message,
        email=str(data.email) if data.email else None,
        contact_permission=data.contact_permission,
    )

    db.add(feedback)
    db.commit()
    db.refresh(feedback)

    return {
        "id": feedback.id,
        "message": "Thank you for your feedback!",
        "status": "success",
    }
