from copy import deepcopy

import pytest
from pydantic import ValidationError

from ai.website_builder.graph.nodes import website_content_generator as generator_module
from ai.website_builder.schemas.website_content import WebsiteContent
from ai.website_builder.services.content_normalizer import (
    normalize_generated_website_content,
)


def _website_payload(sections: list[dict]) -> dict:
    return {
        "website_type": "single_page",
        "business_name": "Flour & Fern",
        "tagline": "Small-batch bakery",
        "sections": sections,
        "seo_title": "Flour & Fern",
        "seo_description": "Bakery in Bengaluru",
    }


def _testimonial_section(items: list[dict], section_type: str = "testimonials") -> dict:
    return {
        "type": section_type,
        "visible": True,
        "headline": "What customers say",
        "items": items,
        "contact_items": [],
        "content": {},
    }


def test_three_testimonials_map_customer_name_to_title():
    payload = _website_payload([
        _testimonial_section([
            {
                "id": 7,
                "customer_name": "Ananya Rao",
                "feedback": "The millet loaf is our weekend staple.",
                "rating": 5,
                "photo_url": "https://cdn.example/ananya.jpg",
            },
            {
                "id": 8,
                "customer_name": "Kiran Shah",
                "feedback": "Lovely brownies.",
                "rating": 4,
                "photo_url": None,
            },
            {
                "id": 9,
                "customer_name": "Meera Iyer",
                "feedback": "Friendly service.",
                "rating": 5,
                "photo_url": "https://cdn.example/meera.jpg",
            },
        ])
    ])

    normalized = normalize_generated_website_content(payload)
    items = normalized["sections"][0]["items"]

    assert [item["title"] for item in items] == [
        "Ananya Rao",
        "Kiran Shah",
        "Meera Iyer",
    ]
    assert items[0]["customer_name"] == "Ananya Rao"
    assert items[0]["rating"] == 5
    assert items[0]["photo_url"] == "https://cdn.example/ananya.jpg"
    assert items[0]["feedback"] == "The millet loaf is our weekend staple."

    validated = WebsiteContent.model_validate(normalized)
    assert [item.title for item in validated.sections[0].items] == [
        "Ananya Rao",
        "Kiran Shah",
        "Meera Iyer",
    ]


def test_existing_title_is_preserved():
    payload = _website_payload([
        _testimonial_section([
            {
                "id": 7,
                "title": "Happy Customer",
                "customer_name": "Ananya Rao",
                "feedback": "Great bread.",
                "rating": 5,
                "photo_url": None,
            }
        ])
    ])

    normalized = normalize_generated_website_content(payload)
    item = normalized["sections"][0]["items"][0]

    assert item["title"] == "Happy Customer"
    assert item["customer_name"] == "Ananya Rao"
    WebsiteContent.model_validate(normalized)


def test_missing_customer_name_is_handled_safely():
    payload = _website_payload([
        _testimonial_section([
            {
                "id": 7,
                "feedback": "Great bread.",
                "rating": 5,
                "photo_url": None,
            },
            {
                "id": 8,
                "customer_name": "   ",
                "feedback": "Nice shop.",
                "rating": 4,
            },
            {
                "id": 9,
                "title": "Kiran Shah",
                "feedback": "Lovely brownies.",
            },
        ])
    ])

    normalized = normalize_generated_website_content(payload)
    items = normalized["sections"][0]["items"]

    assert "title" not in items[0]
    assert "title" not in items[1]
    assert items[2]["title"] == "Kiran Shah"

    with pytest.raises(ValidationError) as exc:
        WebsiteContent.model_validate(normalized)

    error_text = str(exc.value)
    assert "title" in error_text


def test_empty_testimonial_list_passes_validation():
    payload = _website_payload([
        _testimonial_section([]),
    ])

    normalized = normalize_generated_website_content(payload)

    assert normalized["sections"][0]["items"] == []
    validated = WebsiteContent.model_validate(normalized)
    assert validated.sections[0].items == []


def test_other_section_types_remain_unchanged():
    payload = _website_payload([
        {
            "type": "featured_products",
            "headline": "Our products",
            "items": [
                {
                    "id": 1,
                    "title": "Millet Loaf",
                    "customer_name": "Should Not Become Title",
                    "price": 220,
                }
            ],
        },
        {
            "type": "hero",
            "headline": "Bread worth waking up for",
            "items": [],
        },
    ])
    original = deepcopy(payload)

    normalized = normalize_generated_website_content(payload)

    assert normalized == original
    WebsiteContent.model_validate(normalized)


def test_valid_website_content_passes_pydantic_validation():
    payload = _website_payload([
        {
            "type": "hero",
            "headline": "Bread worth waking up for",
            "description": "Millet loaves from Indiranagar.",
            "items": [],
        },
        _testimonial_section(
            [
                {
                    "id": 7,
                    "customer_name": "Ananya Rao",
                    "feedback": "The millet loaf is our weekend staple.",
                    "rating": 5,
                    "photo_url": "https://cdn.example/ananya.jpg",
                }
            ],
            section_type="customer_reviews",
        ),
    ])

    normalized = normalize_generated_website_content(payload)
    validated = WebsiteContent.model_validate(normalized)

    assert validated.business_name == "Flour & Fern"
    assert validated.sections[1].items[0].title == "Ananya Rao"


def test_invalid_unrelated_data_is_still_rejected():
    payload = _website_payload([
        {
            "type": "featured_products",
            "items": [
                {
                    "id": 1,
                    "customer_name": "Not A Product Title",
                    "price": 220,
                }
            ],
        }
    ])

    normalized = normalize_generated_website_content(payload)

    assert "title" not in normalized["sections"][0]["items"][0]
    with pytest.raises(ValidationError) as exc:
        WebsiteContent.model_validate(normalized)

    assert "title" in str(exc.value)


def test_shared_generator_normalizes_testimonials_before_validation(monkeypatch):
    business_context = {
        "business_name": "Flour & Fern",
        "contact": {"email": None, "phone": None, "address": None},
        "social_links": {},
        "products": [],
        "services": [],
        "portfolio": [],
        "testimonials": [
            {
                "id": 7,
                "customer_name": "Ananya Rao",
                "feedback": "The millet loaf is our weekend staple.",
                "rating": 5,
                "photo_url": "https://cdn.example/ananya.jpg",
            },
            {
                "id": 8,
                "customer_name": "Kiran Shah",
                "feedback": "Lovely brownies.",
                "rating": 4,
                "photo_url": None,
            },
            {
                "id": 9,
                "customer_name": "Meera Iyer",
                "feedback": "Friendly service.",
                "rating": 5,
                "photo_url": None,
            },
        ],
    }
    generated = _website_payload([
        _testimonial_section([
            {
                "id": 7,
                "customer_name": "Ananya Rao",
                "feedback": "The millet loaf is our weekend staple.",
                "rating": 5,
                "photo_url": "https://cdn.example/ananya.jpg",
            },
            {
                "id": 8,
                "customer_name": "Kiran Shah",
                "feedback": "Lovely brownies.",
                "rating": 4,
                "photo_url": None,
            },
            {
                "id": 9,
                "customer_name": "Meera Iyer",
                "feedback": "Friendly service.",
                "rating": 5,
                "photo_url": None,
            },
        ])
    ])

    monkeypatch.setattr(generator_module, "AI_MOCK_MODE", True)
    monkeypatch.setattr(
        generator_module.mock_ai_service,
        "mock_website_content",
        lambda state: {"generated_content": generated},
    )

    result = generator_module.website_content_generator_node({
        "business_context": business_context,
        "website_plan": {
            "sections": [{"type": "testimonials"}],
            "optional_sections": [],
        },
    })

    items = result["generated_content"]["sections"][0]["items"]
    assert result["generation_status"] == "content_validated"
    assert [item["title"] for item in items] == [
        "Ananya Rao",
        "Kiran Shah",
        "Meera Iyer",
    ]
    assert items[0]["customer_name"] == "Ananya Rao"
    assert items[0]["rating"] == 5
    assert items[0]["photo_url"] == "https://cdn.example/ananya.jpg"


def test_reviews_alias_is_normalized():
    payload = _website_payload([
        _testimonial_section(
            [
                {
                    "id": 8,
                    "customer_name": "Kiran Shah",
                    "feedback": "Lovely brownies.",
                    "rating": 4,
                }
            ],
            section_type="reviews",
        )
    ])

    normalized = normalize_generated_website_content(payload)
    assert normalized["sections"][0]["items"][0]["title"] == "Kiran Shah"
    WebsiteContent.model_validate(normalized)
