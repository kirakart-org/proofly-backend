
from typing import Any


# --------------------------------------------------
# SECTION TYPE MAPPING
# --------------------------------------------------

PRODUCT_SECTION_TYPES = {
    "product_catalog",
    "products",
    "featured_products",
}

SERVICE_SECTION_TYPES = {
    "services",
    "service_catalog",
    "featured_services",
}

PORTFOLIO_SECTION_TYPES = {
    "portfolio",
    "portfolio_projects",
    "projects",
}

TESTIMONIAL_SECTION_TYPES = {
    "testimonials",
    "reviews",
    "customer_reviews",
}


# --------------------------------------------------
# NORMALIZATION HELPERS
# --------------------------------------------------

def _normalize_text(value: Any) -> str:
    if value is None:
        return ""

    return " ".join(str(value).strip().split()).casefold()


def _normalize_phone(value: Any) -> str:
    if value is None:
        return ""

    return "".join(
        character for character in str(value)
        if character.isdigit()
    )


def _record_lookup(records: list[dict]) -> dict:
    return {
        str(record["id"]): record
        for record in records
        if record.get("id") is not None
    }


def _trusted_record_item(
    generated_item: dict,
    actual_record: dict,
    trusted_fields: list[str],
) -> dict:
    """
    Preserve non-factual generated fields while restoring
    trusted database fields.
    """
    validated_item = dict(generated_item)

    for field in trusted_fields:
        validated_item[field] = actual_record.get(field)

    return validated_item


# --------------------------------------------------
# CONTACT VALIDATION
# --------------------------------------------------

def _validate_contact_items(
    contact_items: list,
    actual_contact: dict,
    social_links: dict,
    warnings: list,
) -> list:
    validated_items = []

    contact_field_mapping = {
        "email": "email",
        "phone": "phone",
        "telephone": "phone",
        "address": "address",
    }

    for item in contact_items:
        if not isinstance(item, dict):
            warnings.append("Invalid contact item removed.")
            continue

        item_type = _normalize_text(item.get("type"))

        # Validate email, phone and address.
        if item_type in contact_field_mapping:
            field = contact_field_mapping[item_type]

            actual_value = actual_contact.get(field)
            generated_value = item.get("value")

            if not actual_value or not generated_value:
                warnings.append(
                    f"Contact item removed because verified "
                    f"{field} information is unavailable."
                )
                continue

            if field == "email":
                matches = (
                    _normalize_text(actual_value)
                    == _normalize_text(generated_value)
                )

            elif field == "phone":
                matches = (
                    _normalize_phone(actual_value)
                    == _normalize_phone(generated_value)
                )

            else:
                matches = (
                    _normalize_text(actual_value)
                    == _normalize_text(generated_value)
                )

            if not matches:
                warnings.append(
                    f"Unverified {field} contact item removed."
                )
                continue

            # Restore the exact database value.
            validated_item = dict(item)
            validated_item["value"] = actual_value

            validated_items.append(validated_item)
            continue

        # Validate social links against database values.
        if item_type in {"social", "social_link"}:
            generated_url = item.get("value")

            verified_urls = [
                value
                for value in social_links.values()
                if isinstance(value, str) and value.strip()
            ]

            matches = any(
                _normalize_text(generated_url)
                == _normalize_text(actual_url)
                for actual_url in verified_urls
            )

            if matches:
                validated_items.append(item)
            else:
                warnings.append(
                    "Unverified social contact item removed."
                )

            continue

        # Fail closed for unknown contact types.
        warnings.append(
            f"Unsupported contact type removed: {item_type}"
        )

    return validated_items


# --------------------------------------------------
# MAIN WEBSITE VALIDATOR
# --------------------------------------------------

def validate_website_content(
    generated_content: dict,
    business_context: dict,
    website_plan: dict | None = None,
) -> dict:
    """
    Validate generated website content against trusted
    business database records.

    V1.1 protections:
    - Business identity validation
    - Product record restoration
    - Service record restoration
    - Portfolio record restoration
    - Testimonial record restoration
    - Contact information verification
    - Approved website section validation

    Returns the same response structure as V1.
    """

    errors = []
    warnings = []

    # Support both wrapped and unwrapped business context.
    if "business_context" in business_context:
        business_context = business_context["business_context"]

    # --------------------------------------------------
    # 1. BUSINESS IDENTITY
    # --------------------------------------------------

    actual_business_name = business_context.get("business_name")

    if generated_content.get("business_name") != actual_business_name:
        errors.append(
            "Business name does not match database record."
        )

    # --------------------------------------------------
    # 2. BUILD TRUSTED DATABASE LOOKUPS
    # --------------------------------------------------

    actual_products = _record_lookup(
        business_context.get("products", [])
    )

    actual_services = _record_lookup(
        business_context.get("services", [])
    )

    actual_portfolio = _record_lookup(
        business_context.get("portfolio", [])
    )

    actual_testimonials = _record_lookup(
        business_context.get("testimonials", [])
    )

    actual_contact = business_context.get("contact") or {}
    social_links = business_context.get("social_links") or {}

    # --------------------------------------------------
    # 3. APPROVED SECTION VALIDATION
    # --------------------------------------------------

    approved_types = None

    if website_plan:
        approved_sections = (
            website_plan.get("sections", [])
            + website_plan.get("optional_sections", [])
        )

        approved_types = {
            section.get("type")
            for section in approved_sections
            if section.get("type")
        }

    # --------------------------------------------------
    # 4. VALIDATE GENERATED SECTIONS
    # --------------------------------------------------

    validated_content = dict(generated_content)
    validated_sections = []

    for section in generated_content.get("sections", []):

        if not isinstance(section, dict):
            warnings.append("Invalid website section removed.")
            continue

        section_type = section.get("type")

        if approved_types is not None and section_type not in approved_types:
            errors.append(
                f"Unapproved section found: {section_type}"
            )
            continue

        validated_section = dict(section)

        # ----------------------------------------------
        # PRODUCT VALIDATION
        # ----------------------------------------------

        if section_type in PRODUCT_SECTION_TYPES:

            validated_items = []

            for item in section.get("items", []):

                if not isinstance(item, dict):
                    warnings.append("Invalid product item removed.")
                    continue

                product_id = item.get("id")
                actual_product = actual_products.get(str(product_id))

                if actual_product is None:
                    warnings.append(
                        f"Unknown product ID removed: {product_id}"
                    )
                    continue

                validated_item = _trusted_record_item(
                    item,
                    actual_product,
                    [
                        "id",
                        "name",
                        "description",
                        "price",
                        "currency",
                        "image_url",
                        "category",
                    ],
                )

                # Preserve the existing frontend's title field.
                validated_item["title"] = actual_product["name"]

                validated_items.append(validated_item)

            validated_section["items"] = validated_items

        # ----------------------------------------------
        # SERVICE VALIDATION
        # ----------------------------------------------

        elif section_type in SERVICE_SECTION_TYPES:

            validated_items = []

            for item in section.get("items", []):

                if not isinstance(item, dict):
                    warnings.append("Invalid service item removed.")
                    continue

                service_id = item.get("id")
                actual_service = actual_services.get(str(service_id))

                if actual_service is None:
                    warnings.append(
                        f"Unknown service ID removed: {service_id}"
                    )
                    continue

                validated_item = _trusted_record_item(
                    item,
                    actual_service,
                    [
                        "id",
                        "name",
                        "description",
                        "type",
                        "price",
                        "currency",
                        "image_url",
                    ],
                )

                validated_item["title"] = actual_service["name"]

                validated_items.append(validated_item)

            validated_section["items"] = validated_items

        # ----------------------------------------------
        # PORTFOLIO VALIDATION
        # ----------------------------------------------

        elif section_type in PORTFOLIO_SECTION_TYPES:

            validated_items = []

            for item in section.get("items", []):

                if not isinstance(item, dict):
                    warnings.append("Invalid portfolio item removed.")
                    continue

                portfolio_id = item.get("id")
                actual_project = actual_portfolio.get(str(portfolio_id))

                if actual_project is None:
                    warnings.append(
                        f"Unknown portfolio ID removed: {portfolio_id}"
                    )
                    continue

                validated_item = _trusted_record_item(
                    item,
                    actual_project,
                    [
                        "id",
                        "title",
                        "description",
                        "category",
                        "image_url",
                        "project_url",
                    ],
                )

                validated_items.append(validated_item)

            validated_section["items"] = validated_items

        # ----------------------------------------------
        # TESTIMONIAL VALIDATION
        # ----------------------------------------------

        elif section_type in TESTIMONIAL_SECTION_TYPES:

            validated_items = []

            for item in section.get("items", []):

                if not isinstance(item, dict):
                    warnings.append("Invalid testimonial item removed.")
                    continue

                testimonial_id = item.get("id")
                actual_testimonial = actual_testimonials.get(
                    str(testimonial_id)
                )

                if actual_testimonial is None:
                    warnings.append(
                        f"Unknown testimonial ID removed: {testimonial_id}"
                    )
                    continue

                validated_item = _trusted_record_item(
                    item,
                    actual_testimonial,
                    [
                        "id",
                        "customer_name",
                        "feedback",
                        "rating",
                        "photo_url",
                    ],
                )

                validated_items.append(validated_item)

            validated_section["items"] = validated_items

        # ----------------------------------------------
        # CONTACT VALIDATION
        # ----------------------------------------------

        if "contact_items" in section:

            validated_section["contact_items"] = (
                _validate_contact_items(
                    contact_items=section.get("contact_items", []),
                    actual_contact=actual_contact,
                    social_links=social_links,
                    warnings=warnings,
                )
            )

        validated_sections.append(validated_section)

    validated_content["sections"] = validated_sections

    # --------------------------------------------------
    # 5. RETURN VALIDATION RESULT
    # --------------------------------------------------

    return {
        "is_valid": len(errors) == 0,
        "validated_content": validated_content,
        "errors": errors,
        "warnings": warnings,
    }
