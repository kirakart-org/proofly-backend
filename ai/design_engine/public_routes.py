"""Public read API for a published Studio website snapshot."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from ai.design_engine.documents import load_public_studio, published_business
from database import get_db
from models import PageView
from subscription_service import require_subscription_access

router = APIRouter(tags=["Public Studio"])


@router.get("/api/v1/pages/{username}/studio")
def get_public_studio_page(username: str, db: Session = Depends(get_db)):
    business = published_business(db, username)
    require_subscription_access(db=db, user_id=business.user_id)
    payload = load_public_studio(db, business)
    if payload.get("exists"):
        db.add(PageView(business_id=business.id))
        db.commit()
    return payload
