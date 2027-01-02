"""Normalize generated website JSON so it matches WebsiteContent."""

from copy import deepcopy
from typing import Any

from ai.website_builder.services.website_validator import (
    TESTIMONIAL_SECTION_TYPES,
)


# Extra aliases the planner or model may emit for testimonial sections.
_TESTIMONIAL_SECTION_ALIASES = TESTIMONIAL_SECTION_TYPES | {
    "testimonial",
    "review",
    "client_reviews",
    "feedback",
    "social_proof",
}


def _normalize_section_type(value: Any) -> str:
    if not isinstance(value, str):
        return ""
    return value.strip().lower().replace("-", "_").replace(" ", "_")


def _non_empty_text(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    text = value.strip()
    return text or None


def _is_testimonial_section(section_type: Any) -> bool:
    return _normalize_section_type(section_type) in _TESTIMONIAL_SECTION_ALIASES


def _normalize_testimonial_item(item: Any) -> Any:
    if not isinstance(item, dict):
        return item

    normalized = dict(item)

    # Keep an existing title. `name` is already accepted by WebsiteItem.
    if _non_empty_text(normalized.get("title")):
        return normalized
    if _non_empty_text(normalized.get("name")):
        return normalized

    customer_name = _non_empty_text(normalized.get("customer_name"))
    if customer_name:
        normalized["title"] = customer_name

    return normalized


def normalize_generated_website_content(payload: Any) -> Any:
    """
    Map testimonial customer_name onto the required WebsiteItem.title field.

    Other section types and unrelated fields are left unchanged. Invalid
    structures are returned as-is so Pydantic can still reject them.
    """
    if not isinstance(payload, dict):
        return payload

    normalized = deepcopy(payload)
    sections = normalized.get("sections")
    if not isinstance(sections, list):
        return normalized

    for section in sections:
        if not isinstance(section, dict):
            continue
        if not _is_testimonial_section(section.get("type")):
            continue

        items = section.get("items")
        if not isinstance(items, list):
            continue

        section["items"] = [
            _normalize_testimonial_item(item) for item in items
        ]

    return normalized
