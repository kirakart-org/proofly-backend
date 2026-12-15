
import json

from pydantic import ValidationError

from ai.website_builder.services.llm_service import get_groq_model
from ai.website_builder.schemas.website_plan import WebsitePlan
from ai.website_builder.graph.prompts.website_planning import WEBSITE_PLANNING_PROMPT
from ai.website_builder.config import AI_MOCK_MODE
from ai.website_builder.services import mock_ai_service

def website_planner_node(state: dict) -> dict:
    if AI_MOCK_MODE:
        return mock_ai_service.mock_website_plan(state)
        
    business_context = state.get("business_context")
    business_analysis = state.get("business_analysis")

    if not business_context:
        raise ValueError("Business context is missing")

    if not business_analysis:
        raise ValueError("Business analysis is missing")

    model = get_groq_model().bind(
        response_format={"type": "json_object"}
    )

    prompt = f"""
Create a single-page website plan.

BUSINESS CONTEXT:
{json.dumps(business_context, ensure_ascii=False)}

BUSINESS ANALYSIS:
{json.dumps(business_analysis, ensure_ascii=False)}

Return ONLY a JSON object matching this exact structure:

{{
    "website_type": "single_page",
    "design_direction": "Design direction as a string",
    "design_description": "Detailed design description",
    "target_audience": [],
    "primary_goal": "Primary website goal",
    "sections": [
        {{
            "type": "hero",
            "priority": 1,
            "purpose": "Section purpose",
            "content_source": ["business_context.description"],
            "required": true
        }}
    ],
    "optional_sections": [],
    "excluded_sections": [],
    "missing_information": []
}}

Rules:
- Do not wrap the result inside a "plan" object.
- Include all required root-level fields.
- Do not invent business facts or delivery promises.
- Do not include test data.
- Do not invent brand colors.
- Do not generate website copy, HTML or CSS.
- Do not create or call tools.
- Return valid JSON only.
"""

    response = model.invoke([
        ("system", WEBSITE_PLANNING_PROMPT),
        ("human", prompt),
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
        website_plan = WebsitePlan.model_validate(parsed_json)

    except (json.JSONDecodeError, ValidationError, TypeError) as exc:
        raise ValueError(
            f"Generated website plan is invalid: {exc}"
        ) from exc

    return {
        "website_plan": website_plan.model_dump(),
        "generation_status": "plan_generated",
    }
