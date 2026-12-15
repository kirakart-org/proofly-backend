
from ai.website_builder.services.website_validator import (
    validate_website_content,
)


def test_website_validator():
    business_context = {
        "business_name": "Zepto Corporations",
        "products": [
            {
                "id": 10,
                "name": "Fresh Apples",
                "description": "Fresh fruit - 1 kg",
                "price": 149,
                "currency": "INR",
                "image_url": "https://example.com/apple.jpg",
            }
        ],
    }

    generated_content = {
        "website_type": "single_page",
        "business_name": "Zepto Corporations",
        "sections": [
            {
                "type": "featured_products",
                "items": [
                    {
                        "id": 10,
                        "title": "Fake Apple Name",
                        "price": 1,
                        "image_url": "https://fake.com/image.jpg",
                    },
                    {
                        "id": 999,
                        "title": "Fake Product",
                        "price": 10,
                    },
                ],
            }
        ],
    }

    result = validate_website_content(
        generated_content=generated_content,
        business_context=business_context,
    )

    assert result["is_valid"] is True

    products = result["validated_content"]["sections"][0]["items"]

    assert len(products) == 1
    assert products[0]["title"] == "Fresh Apples"
    assert products[0]["price"] == 149
    assert products[0]["image_url"] == "https://example.com/apple.jpg"

    assert len(result["warnings"]) == 1
