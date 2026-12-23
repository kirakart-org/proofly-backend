import sys
from pathlib import Path

# Running `python tests/test_validator.py` puts tests/ on sys.path, not the project root.
PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from ai.website_builder.services.website_validator import (
    validate_website_content,
)

business_context = {
    "business_name": "Zepto Corporations",
    "contact": {
        "email": None,
        "phone": None,
        "address": "Chennai, Tamil Nadu, India",
    },
    "social_links": {},
    "products": [],
    "services": [],
    "portfolio": [],
    "testimonials": [],
}

website_plan = {
    "sections": [
        {"type": "contact_information"}
    ],
    "optional_sections": [],
}

generated_content = {
    "business_name": "Zepto Corporations",
    "sections": [
        {
            "type": "contact_information",
            "visible": True,
            "items": [],
            "contact_items": [
                {
                    "label": "Email",
                    "value": "support@zepto.example",
                    "type": "email",
                },
                {
                    "label": "Phone",
                    "value": "+91 90000 00000",
                    "type": "phone",
                },
                {
                    "label": "Address",
                    "value": "Chennai, Tamil Nadu, India",
                    "type": "address",
                },
            ],
        }
    ],
}

result = validate_website_content(
    generated_content,
    business_context,
    website_plan,
)

items = result["validated_content"]["sections"][0]["contact_items"]

print("Remaining contact items:", items)
print("Warnings:", result["warnings"])

assert len(items) == 1
assert items[0]["type"] == "address"

print("CONTACT VALIDATION PASSED")
