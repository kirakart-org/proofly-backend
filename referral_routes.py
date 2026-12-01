# referral_routes.py

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from database import get_db
from models import User, Referral
from security import get_current_user
from referral_service import (
    get_or_create_referral_code,
    evaluate_referrals,
    REFERRALS_REQUIRED,
    REFERRAL_REWARD_DAYS,
)

router = APIRouter(
    prefix="/api/v1/referrals",
    tags=["Referrals"],
)


@router.get("/me")
def get_my_referrals(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    code = get_or_create_referral_code(db, current_user)

    evaluate_referrals(db, current_user.id)

    referrals = (
        db.query(Referral)
        .filter(Referral.referrer_user_id == current_user.id)
        .order_by(Referral.created_at.desc())
        .all()
    )

    qualified_count = sum(
        1 for referral in referrals
        if referral.status == "qualified"
    )

    progress = qualified_count % REFERRALS_REQUIRED
    remaining = REFERRALS_REQUIRED - progress

    return {
        "referral_code": code,
        "referral_link": (
            f"http://localhost:5173/register?ref={code}"
        ),
        "invited_count": len(referrals),
        "qualified_count": qualified_count,
        "qualified_toward_next_reward": progress,
        "referrals_needed": remaining,
        "reward_days": REFERRAL_REWARD_DAYS,
        "referrals": [
            {
                "id": referral.id,
                "status": referral.status,
                "created_at": referral.created_at,
                "qualified_at": referral.qualified_at,
            }
            for referral in referrals
        ],
    }