"""LLM access for the design nodes. Reuses the existing Groq client and mock flag."""

import json

from ai.website_builder import config


def mock_mode() -> bool:
    return bool(config.AI_MOCK_MODE)


def request_json(system: str, payload: dict) -> dict:
    from ai.website_builder.services.llm_service import get_groq_model

    model = get_groq_model().bind(response_format={"type": "json_object"})
    response = model.invoke([("system", system), ("human", json.dumps(payload, ensure_ascii=False))])
    content = response.content
    if isinstance(content, list):
        content = "".join(block.get("text", "") for block in content if isinstance(block, dict))
    parsed = json.loads(content)
    if not isinstance(parsed, dict):
        raise ValueError("Design model did not return a JSON object.")
    return parsed
