
from database import SessionLocal

from ai.website_builder.services.context_service import (
    build_business_context,
)
from ai.website_builder.graph.nodes.business_analysis import (
    business_analysis_node,
)
from ai.website_builder.graph.nodes.website_planner import (
    website_planner_node,
)
from ai.website_builder.graph.nodes.website_content_generator import (
    website_content_generator_node,
)


def test_website_content_generator():
    db = SessionLocal()

    try:
        context_result = build_business_context(
            db=db,
            user_id=24,
            business_id=15,
        )

        assert context_result is not None

        state = {
            "user_id": 24,
            "business_id": 15,
            **context_result,
        }

        state.update(business_analysis_node(state))
        state.update(website_planner_node(state))
        state.update(website_content_generator_node(state))

        generated_content = state["generated_content"]

        assert generated_content["business_name"]
        assert generated_content["website_type"] == "single_page"
        assert len(generated_content["sections"]) > 0

        print("\nGENERATED WEBSITE CONTENT:")
        print(generated_content)

    finally:
        db.close()
