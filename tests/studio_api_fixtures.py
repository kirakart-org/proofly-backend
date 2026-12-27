"""Database seeding for the Studio API tests."""

import uuid
from datetime import datetime, timedelta, timezone

from models import AICreditWallet, AuthSession, Business, PortfolioProject, Product, Service, Testimonial, User
from security import create_access_token


def create_user(db, email: str, credits: int | None = 100) -> tuple[User, dict]:
    user = User(name=email.split("@")[0], email=email, hashed_password="unused")
    db.add(user)
    db.flush()
    if credits is not None:
        db.add(AICreditWallet(user_id=user.id, monthly_credits_balance=credits, purchased_credits_balance=0, monthly_credit_allowance=credits))
    expires = datetime.now(timezone.utc) + timedelta(hours=2)
    session_id = str(uuid.uuid4())
    db.add(AuthSession(id=session_id, user_id=user.id, refresh_token_hash=uuid.uuid4().hex, expires_at=expires))
    db.commit()
    token = create_access_token(user.id, session_id, expires)
    return user, {"Authorization": f"Bearer {token}"}


def create_business(db, user_id: int, context: dict) -> Business:
    brand, contact = context["brand"], context["contact"]
    business = Business(
        user_id=user_id,
        name=context["business_name"],
        username=context["username"],
        bio=context["description"],
        category=context["category"],
        logo_url=brand["logo_url"],
        cover_url=brand["cover_url"],
        theme=brand["theme"] if isinstance(brand["theme"], str) else "violet",
        email=contact["email"],
        phone=contact["phone"],
        address=contact["address"],
        social_links=context["social_links"],
        is_published=False,
    )
    db.add(business)
    db.flush()
    for model, key in ((Product, "products"), (Service, "services"), (PortfolioProject, "portfolio"), (Testimonial, "testimonials")):
        for record in context[key]:
            values = {k: v for k, v in record.items() if k != "id"}
            if model is Service and values.get("price") is None:
                values["price"] = 0
            db.add(model(business_id=business.id, is_visible=True, **values))
    db.commit()
    return business
