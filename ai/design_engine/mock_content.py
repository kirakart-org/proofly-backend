"""Studio-only completion of mock content from the business's own records.

The shared mock generator always describes a grocery store and only emits a
hero and a products section. In mock mode the Studio graph fills in the other
sections the business actually has data for.
"""

import copy

from ai.design_engine.aliases import resolve_kind
from ai.design_engine.business import Business
from ai.design_engine.sanitize import image_url, text
from ai.design_engine.signals import detect_industry
from ai.website_builder.schemas.website_content import WebsiteContent
from ai.website_builder.services.website_validator import validate_website_content

_SECTIONS = (
    ("products", "products", "name", "Our products"),
    ("services", "services", "name", "Our services"),
    ("portfolio", "portfolio", "title", "Our work"),
    ("testimonials", "testimonials", "customer_name", "What customers say"),
)


def complete_mock_content(state: dict) -> dict:
    business = Business.from_context(state.get("business_context"))
    content = copy.deepcopy(state["generated_content"])
    sections = content.setdefault("sections", [])
    present = {resolve_kind(s.get("type")) for s in sections}

    added = []
    for kind, section_type, title_key, headline in _SECTIONS:
        records = list(getattr(business, kind).values())
        if kind == "portfolio":
            records = [r for r in records if image_url(r.get("image_url"))]
        if kind in present or not records:
            continue
        added.append({
            "type": section_type,
            "headline": headline,
            "items": [{"id": r["id"], "title": text(r.get(title_key))} for r in records if text(r.get(title_key))],
        })
    if "about" not in present and business.description:
        added.append({"type": "about", "headline": f"About {business.name}", "description": business.description})
    if "contact" not in present and business.has_contact:
        added.append({"type": "contact", "headline": "Get in touch"})
    sections.extend(added)

    parsed = WebsiteContent.model_validate(content).model_dump()
    result = validate_website_content(parsed, business.raw)
    if not result["is_valid"]:
        raise ValueError(f"Website validation failed: {result['errors']}")

    analysis = dict(state.get("business_analysis") or {})
    if business.category:
        if business.products:
            objective = "Sell products"
        elif business.portfolio and detect_industry(business.category) == "photography":
            objective = "Showcase portfolio"
        elif business.services:
            objective = "Generate leads"
        else:
            objective = "Build awareness"
        analysis.update(
            business_type=business.category,
            industry=business.category,
            target_audience=[],
            business_objective=objective,
            brand_personality=[],
        )
    plan = dict(state.get("website_plan") or {})
    plan.update(design_direction="", primary_goal="", target_audience=[])
    plan["sections"] = [
        {"type": s["type"], "priority": i + 1, "purpose": "", "content_source": [], "required": True}
        for i, s in enumerate(result["validated_content"]["sections"])
    ]
    return {"generated_content": result["validated_content"], "business_analysis": analysis, "website_plan": plan}
