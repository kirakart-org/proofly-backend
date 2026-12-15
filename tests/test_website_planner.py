
from database import SessionLocal

from ai.website_builder.services.context_service import (
    build_business_context
)

from ai.website_builder.graph.nodes.business_analysis import (
    business_analysis_node
)

from ai.website_builder.graph.nodes.website_planner import (
    website_planner_node
)


def test_website_planner():

    db = SessionLocal()

    try:
        context = build_business_context(
            db=db,
            user_id=24,       # Replace with actual user ID
            business_id=15
        )

        assert context is not None

        initial_state = {
            "user_id": 24,
            "business_id": 15,
            "business_context": context,
            "generation_status": "initialized"
        }

        # First node: Business Analysis
        analysis_result = business_analysis_node(initial_state)

        # Pass analysis into the next node
        planner_state = {
            **initial_state,
            **analysis_result
        }

        # Second node: Website Planner
        result = website_planner_node(planner_state)

        print("\nWEBSITE PLAN:")
        print(result["website_plan"])

        assert result["website_plan"]["website_type"] == "single_page"
        assert len(result["website_plan"]["sections"]) > 0

        print("\nWebsite planning completed successfully!")

    finally:
        db.close()
