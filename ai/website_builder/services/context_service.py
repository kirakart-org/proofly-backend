
from sqlalchemy.orm import Session

from models import (
    Business,
    Product,
    Service,
    PortfolioProject,
    Testimonial,
)


def _serialize_price(value):
    """Convert database numeric values into JSON-compatible numbers."""
    if value is None:
        return None
    return float(value)


def build_business_context(
    db: Session,
    user_id: int,
    business_id: int,
) -> dict | None:
    """
    Build structured business context for AI website generation.

    Returns None if the business does not exist or does not
    belong to the authenticated user.
    """

    # 1. Retrieve and verify business ownership
    business = (
        db.query(Business)
        .filter(
            Business.id == business_id,
            Business.user_id == user_id,
        )
        .first()
    )

    if not business:
        return None

    # 2. Retrieve visible products
    products = (
        db.query(Product)
        .filter(
            Product.business_id == business_id,
            Product.is_visible.is_(True),
        )
        .all()
    )

    # 3. Retrieve visible services
    services = (
        db.query(Service)
        .filter(
            Service.business_id == business_id,
            Service.is_visible.is_(True),
        )
        .all()
    )

    # 4. Retrieve visible portfolio projects
    portfolio = (
        db.query(PortfolioProject)
        .filter(
            PortfolioProject.business_id == business_id,
            PortfolioProject.is_visible.is_(True),
        )
        .all()
    )

    # 5. Retrieve visible testimonials
    testimonials = (
        db.query(Testimonial)
        .filter(
            Testimonial.business_id == business_id,
            Testimonial.is_visible.is_(True),
        )
        .all()
    )

    # 6. Assemble structured business context
    context = {
        "business_context": {
            "business_id": business.id,
            "business_name": business.name,
            "username": business.username,
            "description": business.bio,
            "category": business.category,

            "brand": {
                "theme": business.theme,
                "logo_url": business.logo_url,
                "cover_url": business.cover_url,
            },

            "contact": {
                "email": business.email,
                "phone": business.phone,
                "address": business.address,
            },

            "social_links": business.social_links or {},

            "products": [
                {
                    "id": item.id,
                    "name": item.name,
                    "description": item.description,
                    "category": item.category,
                    "price": _serialize_price(item.price),
                    "currency": item.currency,
                    "image_url": item.image_url,
                    "contact_url": item.contact_url,
                }
                for item in products
            ],

            "services": [
                {
                    "id": item.id,
                    "name": item.name,
                    "description": item.description,
                    "type": item.type,
                    "price": _serialize_price(item.price),
                    "currency": item.currency,
                    "image_url": item.image_url,
                }
                for item in services
            ],

            "portfolio": [
                {
                    "id": item.id,
                    "title": item.title,
                    "description": item.description,
                    "category": item.category,
                    "image_url": item.image_url,
                    "project_url": item.project_url,
                }
                for item in portfolio
            ],

            "testimonials": [
                {
                    "id": item.id,
                    "customer_name": item.customer_name,
                    "feedback": item.feedback,
                    "rating": item.rating,
                    "photo_url": item.photo_url,
                }
                for item in testimonials
            ],
        }
    }

    return context
