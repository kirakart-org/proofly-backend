def mock_business_analysis(state: dict) -> dict:
    context = state["business_context"]

    return {
        "business_analysis": {
            "business_type": "Online Grocery Store",
            "industry": "E-commerce",
            "target_audience": ["Online grocery shoppers"],
            "business_objective": "Help customers browse everyday essentials.",
            "primary_offerings": [
                product["name"]
                for product in context.get("products", [])
            ],
            "brand_personality": ["Modern", "Convenient"],
            "recommended_sections": [
                "hero",
                "product_catalog",
                "about",
                "contact",
                "footer",
            ],
            "excluded_content": ["Testimonials without real data"],
            "missing_information": ["Delivery information"],
            "reasoning": "Mock analysis for development testing.",
        }
    }


def mock_website_plan(state: dict) -> dict:
    return {
        "website_plan": {
            "website_type": "single_page",
            "design_direction": "Clean minimalist grocery storefront",
            "design_description": "White background with simple product grids.",
            "target_audience": ["Online grocery shoppers"],
            "primary_goal": "Encourage product browsing.",
            "sections": [
                {
                    "type": "hero",
                    "priority": 1,
                    "purpose": "Introduce the business.",
                    "content_source": ["business_context.description"],
                    "required": True,
                },
                {
                    "type": "featured_products",
                    "priority": 2,
                    "purpose": "Display available products.",
                    "content_source": ["business_context.products"],
                    "required": True,
                },
                {
                    "type": "contact",
                    "priority": 3,
                    "purpose": "Display contact information.",
                    "content_source": ["business_context.contact"],
                    "required": True,
                },
            ],
            "optional_sections": [],
            "excluded_sections": [],
            "missing_information": ["Delivery information"],
        }
    }


def mock_website_content(state: dict) -> dict:
    context = state["business_context"]

    products = [
        {
            "id": p["id"],
            "title": p["name"],
            "description": p.get("description"),
            "image_url": p.get("image_url"),
            "price": p.get("price"),
            "currency": p.get("currency"),
        }
        for p in context.get("products", [])
    ]

    return {
        "generated_content": {
            "website_type": "single_page",
            "business_name": context["business_name"],
            "tagline": context.get("description"),
            "sections": [
                {
                    "type": "hero",
                    "visible": True,
                    "headline": context["business_name"],
                    "description": context.get("description"),
                    "items": [],
                    "content": {},
                },
                {
                    "type": "featured_products",
                    "visible": True,
                    "headline": "Our Products",
                    "items": products,
                    "content": {},
                },
            ],
            "seo_title": context["business_name"],
            "seo_description": context.get("description"),
        }
    }