
import json

from pydantic import ValidationError

from ai.website_builder.config import AI_MOCK_MODE
from ai.website_builder.services.llm_service import get_groq_model
from ai.website_builder.services import mock_ai_service
from ai.website_builder.services.website_validator import (
    validate_website_content,
)
from ai.website_builder.services.content_normalizer import (
    normalize_generated_website_content,
)

from ai.website_builder.schemas.website_content import WebsiteContent

from ai.website_builder.graph.prompts.website_content_generation import (
    SYSTEM_PROMPT,
)


def website_content_generator_node(state: dict) -> dict:
    """
    Generate website content using Mock AI or Groq.

    Pipeline:
    1. Read business context, analysis and website plan.
    2. Generate structured website content.
    3. Validate output using Pydantic.
    4. Validate product data against actual business records.
    5. Return validated website content.
    """

    business_context = state.get("business_context")
    business_analysis = state.get("business_analysis")
    website_plan = state.get("website_plan")

    if not business_context:
        raise ValueError("Business context is missing")

    if not website_plan:
        raise ValueError("Website plan is missing")

    # --------------------------------------------------
    # STEP 1: MOCK AI MODE
    # --------------------------------------------------

    if AI_MOCK_MODE:
        mock_result = mock_ai_service.mock_website_content(state)

        generated_content = mock_result.get("generated_content")

        if not generated_content:
            raise ValueError("Mock website content is missing")

        generated_content = normalize_generated_website_content(
            generated_content
        )

        validated_content = WebsiteContent.model_validate(
            generated_content
        )

    # --------------------------------------------------
    # STEP 2: LIVE AI MODE
    # --------------------------------------------------

    else:
        model = get_groq_model().bind(
            response_format={"type": "json_object"}
        )

        human_prompt = f"""
Generate website content using the supplied information.

BUSINESS CONTEXT:
{json.dumps(business_context, ensure_ascii=False)}

BUSINESS ANALYSIS:
{json.dumps(business_analysis, ensure_ascii=False)}

APPROVED WEBSITE PLAN:
{json.dumps(website_plan, ensure_ascii=False)}

IMPORTANT:
- Generate content only for approved website sections.
- Use actual business information.
- Do not invent products, services, prices or testimonials.
- Preserve actual product IDs and image URLs.
- Do not invent delivery times or business guarantees.
- Do not invent contact details.
- For testimonial items, set title to the customer's actual name.
- Return only valid JSON.
- Do not wrap the output in Markdown code fences.
- Do not create or call tools.

Return JSON matching this structure:

{{
    "website_type": "single_page",
    "business_name": "Business name",
    "tagline": "Optional tagline",
    "sections": [
        {{
            "type": "hero",
            "visible": true,
            "eyebrow": null,
            "headline": "Headline",
            "description": "Description",
            "primary_cta": {{
                "label": "Explore",
                "action": "scroll",
                "url": null
            }},
            "secondary_cta": null,
            "items": [],
            "contact_items": [],
            "content": {{}}
        }}
    ],
    "seo_title": "SEO title",
    "seo_description": "SEO description"
}}
"""

        response = model.invoke([
            ("system", SYSTEM_PROMPT),
            ("human", human_prompt),
        ])

        try:
            raw_content = response.content

            if isinstance(raw_content, list):
                raw_content = "".join(
                    block.get("text", "")
                    for block in raw_content
                    if isinstance(block, dict)
                )

            parsed_json = json.loads(raw_content)
            parsed_json = normalize_generated_website_content(
                parsed_json
            )

            validated_content = WebsiteContent.model_validate(
                parsed_json
            )

        except (
            json.JSONDecodeError,
            ValidationError,
            TypeError,
        ) as exc:
            raise ValueError(
                f"Generated website content is invalid: {exc}"
            ) from exc

    # --------------------------------------------------
    # STEP 3: DATABASE-BACKED VALIDATION
    # --------------------------------------------------

    validation_result = validate_website_content(
        generated_content=validated_content.model_dump(),
        business_context=business_context,
        website_plan=website_plan,
    )

    if not validation_result["is_valid"]:
        raise ValueError(
            "Website validation failed: "
            f"{validation_result['errors']}"
        )

    # --------------------------------------------------
    # STEP 4: RETURN FINAL CONTENT
    # --------------------------------------------------

    return {
        "generated_content": validation_result["validated_content"],
        "validation_errors": validation_result["errors"],
        "generation_status": "content_validated",
    }
