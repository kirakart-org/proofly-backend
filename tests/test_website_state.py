
from ai.website_builder.graph.state import WebsiteGenerationState


def test_website_generation_state():

    state: WebsiteGenerationState = {
        "user_id": 24,
        "business_id": 15,
        "business_context": {
            "business_name": "Zepto Corporations"
        },
        "generation_preferences": {
            "website_type": "single_page",
            "design_style": "modern"
        },
        "generation_status": "initialized"
    }

    assert state["business_id"] == 15
    assert state["business_context"]["business_name"] == "Zepto Corporations"
    assert state["generation_status"] == "initialized"

    print("\nLangGraph state initialized successfully!")
