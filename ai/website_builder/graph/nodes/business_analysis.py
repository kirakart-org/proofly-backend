
import json

from pydantic import ValidationError

from ai.website_builder.services.llm_service import get_groq_model
from ai.website_builder.schemas.business_analysis import BusinessAnalysis
from ai.website_builder.graph.prompts.business_analysis import SYSTEM_PROMPT
from ai.website_builder.config import AI_MOCK_MODE
from ai.website_builder.services import mock_ai_service

def business_analysis_node(state: dict) -> dict:
    if AI_MOCK_MODE:
        return mock_ai_service.mock_business_analysis(state)
        
    business_context = state.get("business_context")

    if not business_context:
        raise ValueError("Business context is missing")

    model = get_groq_model().bind(
        response_format={"type": "json_object"}
    )

    prompt = f"""
Analyze the following business information.

BUSINESS CONTEXT:
{json.dumps(business_context, ensure_ascii=False)}

Return only a valid JSON object matching this schema:

{json.dumps(BusinessAnalysis.model_json_schema())}

Rules:
- Do not create or call tools.
- Do not include Markdown code fences.
- Do not invent business information.
- Return valid JSON only.
"""

    response = model.invoke([
        ("system", SYSTEM_PROMPT),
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

        analysis = BusinessAnalysis.model_validate(parsed_json)

    except (json.JSONDecodeError, ValidationError, TypeError) as exc:
        raise ValueError(
            f"Business analysis output is invalid: {exc}"
        ) from exc

    return {
        "business_analysis": analysis.model_dump(),
    }
