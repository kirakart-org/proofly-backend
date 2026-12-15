
from database import SessionLocal

from ai.website_builder.services.context_service import (
    build_business_context
)

from ai.website_builder.graph.nodes.business_analysis import (
    business_analysis_node
)


def test_business_analysis():

    db = SessionLocal()

    try:
        context = build_business_context(
            db=db,
            user_id=24,       # Replace with actual user ID
            business_id=15
        )

        assert context is not None

        state = {
            "business_id": 15,
            "business_context": context,
            "generation_status": "initialized"
        }

        result = business_analysis_node(state)

        print("\nBUSINESS ANALYSIS:")
        print(result["business_analysis"])

        assert result["business_analysis"]["business_type"]
        assert result["business_analysis"]["recommended_sections"]

        print("\nBusiness analysis completed successfully!")

    finally:
        db.close()
