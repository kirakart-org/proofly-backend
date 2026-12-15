
from ai.website_builder.graph.workflow import run_website_builder


def test_website_builder_full_pipeline():
    initial_state = {
        "user_id": 24,
        "business_id": 15,
        "business_context": {
            "business_id": 15,
            "business_name": "Zepto",
            "username": "zepto",
            "description": "Online grocery shopping",
            "category": "Grocery",
            "brand": {
                "theme": {},
                "logo_url": None,
                "cover_url": None,
            },
            "contact": {
                "email": None,
                "phone": None,
                "address": None,
            },
            "social_links": {},
            "products": [
                {
                    "id": 10,
                    "name": "Fresh Apples",
                    "description": "Fresh apples",
                    "price": 149.0,
                    "currency": "INR",
                    "image_url": None,
                    "category": "Fruits",
                }
            ],
            "services": [],
            "portfolio": [],
            "testimonials": [],
        },
        "generation_status": "initialized",
        "retry_count": 0,
        "validation_errors": [],
    }

    result = run_website_builder(initial_state)

    assert result["business_analysis"]
    assert result["website_plan"]
    assert result["generated_content"]

    assert result["generated_content"]["business_name"] == "Zepto"

    assert result["generation_status"] == "content_validated"

    print("\nLangGraph pipeline completed successfully.")
    print("Business:", result["generated_content"]["business_name"])
    print("Sections:", [
        section["type"]
        for section in result["generated_content"]["sections"]
    ])
