from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from database import get_db
from models import (
    User, Business, PageView, Subscription, SubscriptionPayment
)
from admin.models import AdminUser, AdminSession
from admin.schemas import AdminLoginRequest, AdminLoginResponse, AdminPublic
from admin.security import (
    get_current_admin, issue_admin_token, password_hash, revoke_admin_session
)
from admin.date_filters import date_window, iso

router = APIRouter(prefix="/api/v1/admin", tags=["Prooflynk Super Admin"])
auth_bearer = HTTPBearer(auto_error=False)
REVENUE_STATUSES = ("captured", "paid")


def _pagination(page: int, page_size: int):
    return (page - 1) * page_size


@router.post("/auth/login", response_model=AdminLoginResponse)
def admin_login(data: AdminLoginRequest, request: Request, db: Session = Depends(get_db)):
    admin = db.query(AdminUser).filter(func.lower(AdminUser.email) == data.email.lower()).first()
    if not admin or not admin.is_active or not password_hash.verify(data.password, admin.password_hash):
        raise HTTPException(status_code=401, detail="Invalid email or password")
    token, expires_at = issue_admin_token(db, admin, request)
    return {"access_token": token, "expires_at": expires_at, "admin": admin}


@router.get("/auth/me", response_model=AdminPublic)
def admin_me(admin: AdminUser = Depends(get_current_admin)):
    return admin


@router.post("/auth/logout")
def admin_logout(
    credentials: HTTPAuthorizationCredentials | None = Depends(auth_bearer),
    db: Session = Depends(get_db),
    admin: AdminUser = Depends(get_current_admin),
):
    if credentials:
        revoke_admin_session(db, credentials.credentials)
    return {"success": True, "message": "Admin session revoked"}


@router.get("/overview")
def overview(
    from_date: date | None = None,
    to_date: date | None = None,
    timezone_name: str = "Asia/Kolkata",
    db: Session = Depends(get_db),
    admin: AdminUser = Depends(get_current_admin),
):
    start, end, start_day, end_day = date_window(from_date, to_date, timezone_name)

    total_users = db.query(func.count(User.id)).scalar() or 0
    new_users = db.query(func.count(User.id)).filter(
        User.created_at >= start, User.created_at < end
    ).scalar() or 0
    total_businesses = db.query(func.count(Business.id)).scalar() or 0
    published_businesses = db.query(func.count(Business.id)).filter(
        Business.is_published.is_(True)
    ).scalar() or 0
    new_published = db.query(func.count(Business.id)).filter(
        Business.published_at >= start, Business.published_at < end
    ).scalar() or 0
    page_views = db.query(func.count(PageView.id)).filter(
        PageView.viewed_at >= start, PageView.viewed_at < end
    ).scalar() or 0

    active_subscriptions = db.query(func.count(Subscription.id)).filter(
        Subscription.status == "active"
    ).scalar() or 0
    trialing_subscriptions = db.query(func.count(Subscription.id)).filter(
        Subscription.status == "trialing"
    ).scalar() or 0
    captured_filter = func.lower(SubscriptionPayment.status).in_(REVENUE_STATUSES)
    payment_total = db.query(func.coalesce(func.sum(SubscriptionPayment.amount), 0)).filter(
        captured_filter, SubscriptionPayment.created_at >= start,
        SubscriptionPayment.created_at < end
    ).scalar()
    payments_count = db.query(func.count(SubscriptionPayment.id)).filter(
        captured_filter, SubscriptionPayment.created_at >= start,
        SubscriptionPayment.created_at < end
    ).scalar() or 0

    return {
        "period": {"from_date": start_day.isoformat(), "to_date": end_day.isoformat(),
                   "timezone": timezone_name},
        "kpis": {
            "total_users": total_users,
            "new_users_in_period": new_users,
            "total_businesses": total_businesses,
            "published_businesses": published_businesses,
            "businesses_published_in_period": new_published,
            "page_views_in_period": page_views,
            "active_subscriptions": active_subscriptions,
            "trialing_subscriptions": trialing_subscriptions,
            "revenue_in_period": float(payment_total or 0),
            "successful_payments_in_period": payments_count,
            "currency": "INR",
        },
        "notes": [
            "Business creation date is not stored by the supplied Business model; published_at is used for business publishing metrics.",
            "Page views are raw view events, not unique visitors.",
            "Revenue includes payment statuses captured and paid only.",
        ],
    }


@router.get("/analytics/trends")
def analytics_trends(
    from_date: date | None = None,
    to_date: date | None = None,
    timezone_name: str = "Asia/Kolkata",
    db: Session = Depends(get_db),
    admin: AdminUser = Depends(get_current_admin),
):
    start, end, start_day, end_day = date_window(from_date, to_date, timezone_name)
    # Convert UTC timestamps to the requested local timezone before grouping.
    # The supplied production database is Neon PostgreSQL.
    local_user_day = func.date(func.timezone(timezone_name, User.created_at))
    local_business_day = func.date(func.timezone(timezone_name, Business.published_at))
    local_view_day = func.date(func.timezone(timezone_name, PageView.viewed_at))
    local_payment_day = func.date(func.timezone(timezone_name, SubscriptionPayment.created_at))

    user_rows = db.query(local_user_day, func.count(User.id)).filter(
        User.created_at >= start, User.created_at < end
    ).group_by(local_user_day).all()
    business_rows = db.query(local_business_day, func.count(Business.id)).filter(
        Business.published_at.is_not(None), Business.published_at >= start,
        Business.published_at < end
    ).group_by(local_business_day).all()
    view_rows = db.query(local_view_day, func.count(PageView.id)).filter(
        PageView.viewed_at >= start, PageView.viewed_at < end
    ).group_by(local_view_day).all()
    payment_rows = db.query(
        local_payment_day,
        func.coalesce(func.sum(SubscriptionPayment.amount), 0)
    ).filter(
        func.lower(SubscriptionPayment.status).in_(REVENUE_STATUSES),
        SubscriptionPayment.created_at >= start,
        SubscriptionPayment.created_at < end,
    ).group_by(local_payment_day).all()

    def to_map(rows):
        return {str(day): float(value) for day, value in rows}
    maps = [to_map(user_rows), to_map(business_rows), to_map(view_rows), to_map(payment_rows)]
    labels, users, published, views, revenue = [], [], [], [], []
    current = start_day
    while current <= end_day:
        key = current.isoformat()
        labels.append(key)
        users.append(int(maps[0].get(key, 0)))
        published.append(int(maps[1].get(key, 0)))
        views.append(int(maps[2].get(key, 0)))
        revenue.append(maps[3].get(key, 0.0))
        from datetime import timedelta
        current += timedelta(days=1)
    return {
        "period": {"from_date": start_day.isoformat(), "to_date": end_day.isoformat(),
                   "timezone": timezone_name},
        "series": {
            "new_users": {"labels": labels, "data": users},
            "businesses_published": {"labels": labels, "data": published},
            "page_views": {"labels": labels, "data": views},
            "revenue_inr": {"labels": labels, "data": revenue},
        },
    }


@router.get("/users")
def list_users(
    q: str | None = Query(default=None, max_length=200),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    from_date: date | None = None,
    to_date: date | None = None,
    timezone_name: str = "Asia/Kolkata",
    db: Session = Depends(get_db),
    admin: AdminUser = Depends(get_current_admin),
):
    query = db.query(User)
    if q:
        term = f"%{q.strip()}%"
        query = query.filter(or_(User.name.ilike(term), User.email.ilike(term)))
    if from_date or to_date:
        start, end, _, _ = date_window(from_date, to_date, timezone_name)
        query = query.filter(User.created_at >= start, User.created_at < end)
    total = query.count()
    rows = query.order_by(User.created_at.desc()).offset(_pagination(page, page_size)).limit(page_size).all()
    return {
        "page": page, "page_size": page_size, "total": total,
        "items": [{
            "id": u.id, "name": u.name, "email": u.email,
            "auth_provider": u.auth_provider, "created_at": iso(u.created_at),
            "business_count": len(u.businesses) if u.businesses is not None else 0,
        } for u in rows],
    }


@router.get("/businesses")
def list_businesses(
    q: str | None = Query(default=None, max_length=200),
    published: Optional[bool] = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
    admin: AdminUser = Depends(get_current_admin),
):
    query = db.query(Business, User).join(User, Business.user_id == User.id)
    if q:
        term = f"%{q.strip()}%"
        query = query.filter(or_(Business.name.ilike(term), Business.username.ilike(term),
                                 Business.category.ilike(term), User.email.ilike(term)))
    if published is not None:
        query = query.filter(Business.is_published.is_(published))
    total = query.count()
    rows = query.order_by(Business.published_at.desc().nullslast(), Business.id.desc()).offset(
        _pagination(page, page_size)
    ).limit(page_size).all()
    return {
        "page": page, "page_size": page_size, "total": total,
        "items": [{
            "id": b.id, "name": b.name, "username": b.username,
            "category": b.category, "is_published": bool(b.is_published),
            "published_at": iso(b.published_at), "owner_id": u.id,
            "owner_name": u.name, "owner_email": u.email,
            "public_url": f"https://{b.username}.prooflynk.app",
        } for b, u in rows],
    }


@router.get("/subscriptions")
def subscriptions(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    status: str | None = None,
    plan_code: str | None = None,
    db: Session = Depends(get_db),
    admin: AdminUser = Depends(get_current_admin),
):
    counts = db.query(Subscription.status, func.count(Subscription.id)).group_by(
        Subscription.status
    ).all()
    query = db.query(Subscription, User).join(User, Subscription.user_id == User.id)
    if status:
        query = query.filter(Subscription.status == status)
    if plan_code:
        query = query.filter(Subscription.plan_code == plan_code)
    total = query.count()
    rows = query.order_by(Subscription.created_at.desc()).offset(_pagination(page, page_size)).limit(page_size).all()
    return {
        "distribution": {str(k): int(v) for k, v in counts},
        "page": page, "page_size": page_size, "total": total,
        "items": [{
            "id": s.id, "user_id": u.id, "user_name": u.name, "user_email": u.email,
            "plan_code": s.plan_code, "status": s.status,
            "trial_start": iso(s.trial_start), "trial_end": iso(s.trial_end),
            "current_start": iso(s.current_start), "current_end": iso(s.current_end),
            "cancel_at_cycle_end": bool(s.cancel_at_cycle_end),
            "created_at": iso(s.created_at),
        } for s, u in rows],
    }


@router.get("/revenue")
def revenue(
    from_date: date | None = None,
    to_date: date | None = None,
    timezone_name: str = "Asia/Kolkata",
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
    admin: AdminUser = Depends(get_current_admin),
):
    start, end, start_day, end_day = date_window(from_date, to_date, timezone_name)
    successful = func.lower(SubscriptionPayment.status).in_(REVENUE_STATUSES)
    base = db.query(SubscriptionPayment).filter(
        SubscriptionPayment.created_at >= start,
        SubscriptionPayment.created_at < end,
    )
    total_amount = base.filter(successful).with_entities(
        func.coalesce(func.sum(SubscriptionPayment.amount), 0)
    ).scalar()
    successful_count = base.filter(successful).count()
    failed_count = base.filter(~successful).count()
    total_rows = base.count()
    rows = base.order_by(SubscriptionPayment.created_at.desc()).offset(
        _pagination(page, page_size)
    ).limit(page_size).all()
    return {
        "period": {"from_date": start_day.isoformat(), "to_date": end_day.isoformat(),
                   "timezone": timezone_name},
        "summary": {"gross_successful_amount": float(total_amount or 0),
                    "successful_payments": successful_count,
                    "other_status_payments": failed_count, "currency": "INR"},
        "page": page, "page_size": page_size, "total": total_rows,
        "items": [{
            "id": p.id, "user_id": p.user_id, "subscription_id": p.subscription_id,
            "razorpay_payment_id": p.razorpay_payment_id, "amount": float(p.amount),
            "currency": p.currency, "status": p.status, "created_at": iso(p.created_at),
        } for p in rows],
    }
