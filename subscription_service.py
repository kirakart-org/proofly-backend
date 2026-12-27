from datetime import datetime, timedelta, timezone

from fastapi import HTTPException
from sqlalchemy.orm import Session

from models import (
    Subscription,
    AICreditWallet,
    AICreditTransaction,
)


TRIAL_DAYS = 30
GRACE_DAYS = 5


PLANS = {
    "free_trial": {
        "name": "Free Trial",
        "ai_credits": 100,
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
        "plan_id_env": "RAZORPAY_PRO_PLAN_ID",
        "ai_credits": 500,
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
        "plan_id_env": "RAZORPAY_BUSINESS_PLAN_ID",
        "ai_credits": 2000,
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



def allocate_monthly_ai_credits(
    db: Session,
    subscription: Subscription,
    period_start: datetime,
    period_end: datetime,
):
    """
    Reset a user's monthly AI credit balance for a new subscription period.

    Purchased credits are never changed. The caller owns the transaction and
    should commit after the subscription webhook has completed successfully.
    Returns the wallet, or None when the subscription/period is not eligible.
    """
    if not subscription or subscription.status != "active":
        return None

    if not period_start or not period_end or period_end <= period_start:
        return None

    plan = PLANS.get(subscription.plan_code)
    if not plan:
        return None

    allowance = int(plan.get("ai_credits", 0))
    if allowance <= 0:
        return None

    # Use the canonical date-based key also used to initialize existing
    # billing periods manually. This prevents a webhook replay from creating
    # a second allocation for the same subscription period.
    start_key = period_start.isoformat()
    end_key = period_end.isoformat()
    period_start_key = period_start.date().isoformat()
    period_end_key = period_end.date().isoformat()
    idempotency_key = (
        f"monthly_grant:subscription:{subscription.id}:"
        f"{period_start_key}:{period_end_key}"
    )

    # Lock the wallet row so two webhook workers cannot reset it concurrently.
    wallet = (
        db.query(AICreditWallet)
        .filter(AICreditWallet.user_id == subscription.user_id)
        .with_for_update()
        .first()
    )

    if wallet is None:
        wallet = AICreditWallet(
            user_id=subscription.user_id,
            monthly_credits_balance=0,
            purchased_credits_balance=0,
            monthly_credit_allowance=0,
        )
        db.add(wallet)
        db.flush()

    # The unique idempotency key is the durable protection against duplicate
    # grants for the same subscription billing period.
    existing_grant = (
        db.query(AICreditTransaction)
        .filter(AICreditTransaction.idempotency_key == idempotency_key)
        .first()
    )
    if existing_grant:
        return wallet

    previous_balance = int(wallet.monthly_credits_balance or 0)

    wallet.monthly_credits_balance = allowance
    wallet.monthly_credit_allowance = allowance
    wallet.billing_period_start = period_start
    wallet.billing_period_end = period_end

    db.add(
        AICreditTransaction(
            user_id=subscription.user_id,
            credit_bucket="monthly",
            transaction_type="allocation",
            # Delta accounts for unused monthly credits being replaced.
            amount=allowance - previous_balance,
            balance_after=allowance,
            description=f"{plan['name']} monthly AI credit allocation",
            reference_id=f"subscription:{subscription.id}",
            idempotency_key=idempotency_key,
            metadata_json={
                "subscription_id": subscription.id,
                "plan_code": subscription.plan_code,
                "allowance": allowance,
                "period_start": start_key,
                "period_end": end_key,
            },
        )
    )

    db.flush()
    return wallet



def allocate_trial_ai_credits(db: Session, subscription: Subscription):
    """
    Initialize the 30-day trial credit allowance.

    The caller owns the transaction and must commit after this function.
    Purchased credits are never modified. Repeated calls for the same trial
    period are protected by a unique idempotency key.
    """
    if (
        not subscription
        or subscription.plan_code != "free_trial"
        or subscription.status != "trialing"
    ):
        return None

    period_start = subscription.trial_start
    period_end = subscription.trial_end

    if not period_start or not period_end or period_end <= period_start:
        return None

    plan = PLANS.get("free_trial")
    allowance = int(plan.get("ai_credits", 0)) if plan else 0
    if allowance <= 0:
        return None

    period_start_key = period_start.date().isoformat()
    period_end_key = period_end.date().isoformat()
    idempotency_key = (
        f"trial_grant:subscription:{subscription.id}:"
        f"{period_start_key}:{period_end_key}"
    )

    wallet = (
        db.query(AICreditWallet)
        .filter(AICreditWallet.user_id == subscription.user_id)
        .with_for_update()
        .first()
    )

    if wallet is None:
        wallet = AICreditWallet(
            user_id=subscription.user_id,
            monthly_credits_balance=0,
            purchased_credits_balance=0,
            monthly_credit_allowance=0,
        )
        db.add(wallet)
        db.flush()

    existing_grant = (
        db.query(AICreditTransaction)
        .filter(AICreditTransaction.idempotency_key == idempotency_key)
        .first()
    )
    if existing_grant:
        return wallet

    previous_balance = int(wallet.monthly_credits_balance or 0)

    # Registration may already have initialized the trial wallet directly.
    # If its period and allowance already match, record the grant key without
    # restoring credits the user may have spent since registration.
    wallet_already_initialized = (
        wallet.billing_period_start == period_start
        and wallet.billing_period_end == period_end
        and int(wallet.monthly_credit_allowance or 0) == allowance
    )

    if wallet_already_initialized:
        allocation_amount = 0
        balance_after = previous_balance
    else:
        wallet.monthly_credits_balance = allowance
        wallet.monthly_credit_allowance = allowance
        wallet.billing_period_start = period_start
        wallet.billing_period_end = period_end
        allocation_amount = allowance - previous_balance
        balance_after = allowance

    db.add(
        AICreditTransaction(
            user_id=subscription.user_id,
            credit_bucket="monthly",
            transaction_type="allocation",
            amount=allocation_amount,
            balance_after=balance_after,
            description="Free Trial AI credit allocation",
            reference_id=f"subscription:{subscription.id}",
            idempotency_key=idempotency_key,
            metadata_json={
                "subscription_id": subscription.id,
                "plan_code": "free_trial",
                "allowance": allowance,
                "period_start": period_start.isoformat(),
                "period_end": period_end.isoformat(),
            },
        )
    )

    db.flush()
    return wallet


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