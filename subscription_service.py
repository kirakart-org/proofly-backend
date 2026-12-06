from datetime import datetime, timedelta, timezone

from fastapi import HTTPException
from sqlalchemy.orm import Session

from models import Subscription


TRIAL_DAYS = 30
GRACE_DAYS = 5


PLANS = {
    "free_trial": {
        "name": "Free Trial",
        "limits": {
            "businesses": 1,
            "portfolio": 15,
            "products": 25,
            "testimonials": 20,
        },
    },
    "pro": {
        "name": "Pro",
        "amount": 19900,
        "currency": "INR",
        "plan_id_env": "plan_U63JNzZ264tZjI",
        "limits": {
            "businesses": 3,
            "portfolio": 15,
            "products": 25,
            "testimonials": 20,
        },
    },
    "business": {
        "name": "Business",
        "amount": 49900,
        "currency": "INR",
        "plan_id_env": "plan_U61xhip739UaKV",
        "limits": {
            "businesses": 10,
            "portfolio": None,
            "products": None,
            "testimonials": None,
        },
    },
}
def utc_now():
    return datetime.now(timezone.utc)


def get_user_subscription(db: Session, user_id: int):
    now = utc_now()

    # First: active paid subscription
    active_paid = (
        db.query(Subscription)
        .filter(
            Subscription.user_id == user_id,
            Subscription.plan_code.in_(["pro", "business"]),
            Subscription.status == "active",
        )
        .order_by(Subscription.created_at.desc())
        .first()
    )

    if active_paid:
        return active_paid

    # Second: valid free trial
    valid_trial = (
        db.query(Subscription)
        .filter(
            Subscription.user_id == user_id,
            Subscription.plan_code == "free_trial",
            Subscription.status == "trialing",
            Subscription.trial_end > now,
        )
        .order_by(Subscription.created_at.desc())
        .first()
    )

    if valid_trial:
        return valid_trial

    # Otherwise: latest subscription, including expired or pending
    return (
        db.query(Subscription)
        .filter(Subscription.user_id == user_id)
        .order_by(Subscription.created_at.desc())
        .first()
    )

def create_trial(db: Session, user_id: int):
    now = utc_now()

    subscription = Subscription(
        user_id=user_id,
        plan_code="free_trial",
        status="trialing",
        trial_start=now,
        trial_end=now + timedelta(days=TRIAL_DAYS),
    )

    db.add(subscription)
    db.commit()
    db.refresh(subscription)

    return subscription


def subscription_has_access(subscription):
    if not subscription:
        return False

    now = utc_now()
    bonus_days = max(
        0,
        int(getattr(subscription, "referral_bonus_days", 0) or 0),
    )
    bonus = timedelta(days=bonus_days)

    if subscription.status == "trialing":
        return (
            subscription.trial_end is not None
            and subscription.trial_end + bonus > now
        )

    if subscription.status == "active":
        if subscription.current_end is None:
            return True

        return subscription.current_end + bonus > now

    if subscription.status == "past_due":
        if subscription.current_end is None:
            return False

        grace_end = (
            subscription.current_end
            + timedelta(days=GRACE_DAYS)
            + bonus
        )

        return grace_end > now

    return False


def require_subscription_access(db: Session, user_id: int):
    subscription = get_user_subscription(db, user_id)

    if not subscription_has_access(subscription):
        raise HTTPException(
            status_code=402,
            detail={
                "code": "SUBSCRIPTION_REQUIRED",
                "message": "Your trial or subscription has expired.",
            },
        )

    return subscription


def get_entitlement(db: Session, user_id: int):
    subscription = get_user_subscription(db, user_id)

    if not subscription:
        return {
            "plan": "free_trial",
            "status": "expired",
            "has_access": False,
            "limits": PLANS["pro"]["limits"],
        }

    plan_code = subscription.plan_code

    # Trial uses the Pro limits during the trial period
    limits_plan = "free_trial" if plan_code == "free_trial" else plan_code
    plan = PLANS.get(limits_plan)

    limits = (
        plan["limits"]
        if plan
        else {
            "portfolio": 0,
            "products": 0,
            "testimonials": 0,
        }
    )

    return {
        "plan": plan_code,
        "status": subscription.status,
        "has_access": subscription_has_access(subscription),
        "limits": limits,
    }