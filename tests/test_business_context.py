
from database import SessionLocal
from ai.website_builder.services.context_service import build_business_context


def test_business_context():
    db = SessionLocal()

    try:
        # Replace these with an existing test user's IDs
        user_id = 24
        business_id = 15

        context = build_business_context(
            db=db,
            user_id=user_id,
            business_id=business_id,
        )

        assert context is not None, "Business not found or access denied"

        print("\nBUSINESS CONTEXT:")
        print(context)

        assert "business_context" in context

        business = context["business_context"]

        assert business["business_id"] == business_id
        assert "products" in business
        assert "services" in business
        assert "portfolio" in business
        assert "testimonials" in business

    finally:
        db.close()
