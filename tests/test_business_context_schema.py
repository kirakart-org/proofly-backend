
from database import SessionLocal
from ai.website_builder.services.context_service import build_business_context
from ai.website_builder.schemas.business_context import BusinessContextResponse


def test_business_context_schema():
    db = SessionLocal()

    try:
        context = build_business_context(
            db=db,
            user_id=24,       # Replace with your actual user ID
            business_id=15  # Your Zepto business ID
        )

        assert context is not None

        validated_context = BusinessContextResponse.model_validate(context)

        print("\nVALIDATED BUSINESS CONTEXT:")
        print(validated_context.model_dump())

        assert validated_context.business_context.business_name == "Zepto Corporations"

        print("\nBusiness context schema validation successful!")

    finally:
        db.close()
