
from typing import Any


def validate_website_content(
    generated_content: dict,
    business_context: dict,
    website_plan: dict | None = None,
) -> dict:
    """
    Validate generated website content against actual business data.

    Product details are restored from the database context.
    Unknown products are removed.
    """

    errors = []
    warnings = []

    if "business_context" in business_context:
        business_context = business_context["business_context"]

    # Validate business identity
    actual_business_name = business_context.get("business_name")

    if generated_content.get("business_name") != actual_business_name:
        errors.append("Business name does not match database record.")

    # Build trusted product lookup
    actual_products = {
        product["id"]: product
        for product in business_context.get("products", [])
    }

    validated_content = generated_content.copy()
    validated_sections = []

    for section in generated_content.get("sections", []):
        validated_section = section.copy()

        validated_items = []

        for item in section.get("items", []):

            product_id = item.get("id")

            # Only validate product records in product sections
            if section.get("type") in (
                "featured_products",
                "product_catalog",
                "products",
            ):
                actual_product = actual_products.get(product_id)

                if actual_product is None:
                    warnings.append(
                        f"Unknown product ID removed: {product_id}"
                    )
                    continue

                # Restore trusted database fields
                validated_item = {
                    **item,
                    "id": actual_product["id"],
                    "title": actual_product["name"],
                    "description": actual_product.get("description"),
                    "price": actual_product.get("price"),
                    "currency": actual_product.get("currency"),
                    "image_url": actual_product.get("image_url"),
                }

                validated_items.append(validated_item)

            else:
                validated_items.append(item)

        validated_section["items"] = validated_items
        validated_sections.append(validated_section)

    validated_content["sections"] = validated_sections

    # Check approved website sections
    if website_plan:
        approved_types = {
            section["type"]
            for section in website_plan.get("sections", [])
        }

        for section in validated_sections:
            if section.get("type") not in approved_types:
                errors.append(
                    f"Unapproved section found: {section.get('type')}"
                )

    return {
        "is_valid": len(errors) == 0,
        "validated_content": validated_content,
        "errors": errors,
        "warnings": warnings,
    }
