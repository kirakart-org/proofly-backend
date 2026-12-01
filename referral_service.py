# referral_service.py

import secrets
import string

from datetime import datetime, timedelta, timezone

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from models import User, Business, Subscription, Referral, ReferralReward


REFERRALS_REQUIRED = 5
REFERRAL_REWARD_DAYS = 30
REFERRAL_ACTIVE_DAYS = 7


def utc_now():
    return datetime.now(timezone.utc)


def generate_referral_code(db: Session) -> str:
    alphabet = string.ascii_uppercase + string.digits

    for _ in range(20):
        code = "PF" + "".join(
            secrets.choice(alphabet) for _ in range(8)
        )

        exists = (
            db.query(User.id)
            .filter(User.referral_code == code)
            .first()
        )

        if not exists:
            return code

    raise RuntimeError("Could not generate a unique referral code")


def get_or_create_referral_code(
    db: Session,
    user: User,
    *,
    commit: bool = True,
) -> str:
    if user.referral_code:
        return user.referral_code

    user.referral_code = generate_referral_code(db)

    try:
        db.flush()
        if commit:
            db.commit()
            db.refresh(user)
    except IntegrityError:
        if commit:
            db.rollback()
            db.refresh(user)

            if user.referral_code:
                return user.referral_code

        raise

    return user.referral_code


def attach_referral(
    db: Session,
    referred_user: User,
    referral_code: str | None,
    *,
    commit: bool = True,
) -> None:
    if not referral_code:
        return

    code = referral_code.strip().upper()
    if not code:
        return

    referrer = (
        db.query(User)
        .filter(User.referral_code == code)
        .first()
    )

    # Invalid or self-referral codes must not block registration.
    if not referrer or referrer.id == referred_user.id:
        return

    existing = (
        db.query(Referral.id)
        .filter(Referral.referred_user_id == referred_user.id)
        .first()
    )

    if existing:
        return

    referral = Referral(
        referrer_user_id=referrer.id,
        referred_user_id=referred_user.id,
        status="pending",
    )

    db.add(referral)

    try:
        db.flush()
        if commit:
            db.commit()
    except IntegrityError:
        if commit:
            db.rollback()
        else:
            raise


def apply_referral_reward(db: Session, user_id: int) -> None:
    subscription = (
        db.query(Subscription)
        .filter(Subscription.user_id == user_id)
        .order_by(Subscription.created_at.desc())
        .with_for_update()
        .first()
    )

    now = utc_now()

    if not subscription:
        subscription = Subscription(
            user_id=user_id,
            plan_code="free_trial",
            status="trialing",
            trial_start=now,
            trial_end=now,
            referral_bonus_days=REFERRAL_REWARD_DAYS,
        )
        db.add(subscription)
        db.flush()
        return

    if subscription.status in ("cancelled", "canceled", "expired"):
        subscription.plan_code = "free_trial"
        subscription.status = "trialing"
        subscription.trial_start = now
        subscription.trial_end = now

    subscription.referral_bonus_days = (
        (subscription.referral_bonus_days or 0)
        + REFERRAL_REWARD_DAYS
    )


def evaluate_referrals(db: Session, referrer_user_id: int) -> None:
    cutoff = utc_now() - timedelta(days=REFERRAL_ACTIVE_DAYS)
    db.query(User.id).filter(
    User.id == referrer_user_id
    ).with_for_update().first()

    pending_referrals = (
        db.query(Referral)
        .filter(
            Referral.referrer_user_id == referrer_user_id,
            Referral.status == "pending",
        )
        .with_for_update()
        .all()
    )

    for referral in pending_referrals:
        business = (
            db.query(Business)
            .filter(
                Business.user_id == referral.referred_user_id,
                Business.is_published.is_(True),
                Business.published_at.isnot(None),
                Business.published_at <= cutoff,
            )
            .order_by(Business.id.asc())
            .first()
        )

        if business:
            referral.business_id = business.id
            referral.status = "qualified"
            referral.qualified_at = utc_now()

    db.flush()

    qualified_count = (
        db.query(Referral.id)
        .filter(
            Referral.referrer_user_id == referrer_user_id,
            Referral.status == "qualified",
        )
        .count()
    )

    qualified_milestone = (
        qualified_count // REFERRALS_REQUIRED
    ) * REFERRALS_REQUIRED

    already_rewarded = (
        db.query(ReferralReward.milestone_count)
        .filter(ReferralReward.user_id == referrer_user_id)
        .order_by(ReferralReward.milestone_count.desc())
        .first()
    )

    rewarded_milestone = (
        already_rewarded[0] if already_rewarded else 0
    )

    for milestone in range(
        rewarded_milestone + REFERRALS_REQUIRED,
        qualified_milestone + 1,
        REFERRALS_REQUIRED,
    ):
        reward = ReferralReward(
            user_id=referrer_user_id,
            milestone_count=milestone,
            reward_days=REFERRAL_REWARD_DAYS,
        )

        db.add(reward)
        db.flush()

        apply_referral_reward(db, referrer_user_id)

    db.commit()