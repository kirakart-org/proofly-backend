"""Separate LangGraph workflow that produces validated StudioData."""

from collections.abc import Callable
from typing import Any

from langgraph.graph import END, START, StateGraph

from ai.design_engine import ai_client
from ai.design_engine.business import unwrap_context
from ai.design_engine.mock_content import complete_mock_content
from ai.design_engine.converter import ConversionError, convert_generation_state
from ai.design_engine.signals import parse_preferences
from ai.design_engine.nodes import design_director_node, layout_composer_node, studio_conversion_node, studio_validation_node
from ai.website_builder.graph.nodes.business_analysis import business_analysis_node
from ai.website_builder.graph.nodes.website_content_generator import website_content_generator_node
from ai.website_builder.graph.nodes.website_planner import website_planner_node
from ai.website_builder.graph.state import WebsiteGenerationState


class StudioGenerationState(WebsiteGenerationState, total=False):
    design_preferences: dict[str, Any]
    design_input: dict[str, Any]
    design_direction: dict[str, Any]
    layout_composition: dict[str, Any]
    design_source: str
    design_repairs: list[dict[str, Any]]
    studio_data: dict[str, Any]
    studio_warnings: list[dict[str, Any]]
    unmapped_links: list[dict[str, Any]]
    studio_status: str


def _has_validated_content(state: dict) -> bool:
    return isinstance(state.get("generated_content"), dict) and state.get("generation_status") in ("content_validated", "completed")


def _entry(state: dict) -> str:
    return "prepare_design" if _has_validated_content(state) else "business_analysis"


def prepare_design_node(state: dict) -> dict:
    """Confirm the content can be converted before spending design calls on it."""
    result = convert_generation_state(state)
    if not result.is_valid:
        raise ConversionError(result.errors)
    return {"studio_status": "content_ready"}


def _with_brief(state: dict) -> dict:
    """Expose the user's design brief to the planning and content models."""
    prefs = parse_preferences(state.get("design_preferences"))
    analysis = state.get("business_analysis")
    if not prefs.notes or not isinstance(analysis, dict):
        return state
    brief = {"request": prefs.notes, "style": prefs.style or ""}
    return {**state, "business_analysis": {**analysis, "user_design_brief": brief}}


def planning_node(state: dict) -> dict:
    return website_planner_node(_with_brief(state))


def content_generation_node(state: dict) -> dict:
    output = website_content_generator_node(_with_brief(state))
    if ai_client.mock_mode():
        return {**output, **complete_mock_content({**state, **output})}
    return output


def build_studio_graph():
    graph = StateGraph(StudioGenerationState)
    graph.add_node("business_analysis", business_analysis_node)
    graph.add_node("website_planner", planning_node)
    graph.add_node("content_generation", content_generation_node)
    graph.add_node("prepare_design", prepare_design_node)
    graph.add_node("design_director", design_director_node)
    graph.add_node("layout_composer", layout_composer_node)
    graph.add_node("studio_conversion", studio_conversion_node)
    graph.add_node("studio_validation", studio_validation_node)

    graph.add_conditional_edges(START, _entry, ["business_analysis", "prepare_design"])
    graph.add_edge("business_analysis", "website_planner")
    graph.add_edge("website_planner", "content_generation")
    graph.add_edge("content_generation", "prepare_design")
    graph.add_edge("prepare_design", "design_director")
    graph.add_edge("design_director", "layout_composer")
    graph.add_edge("layout_composer", "studio_conversion")
    graph.add_edge("studio_conversion", "studio_validation")
    graph.add_edge("studio_validation", END)
    return graph.compile()


studio_graph = build_studio_graph()


def run_studio_generation(initial_state: dict, on_step: Callable[[str, dict], None] | None = None) -> dict:
    """Run the Studio generation graph without touching the caller's state."""
    state = dict(initial_state)
    state["business_context"] = unwrap_context(state.get("business_context"))
    state.setdefault("generation_status", "initialized")
    state.setdefault("retry_count", 0)
    state.setdefault("validation_errors", [])
    if on_step is None:
        return studio_graph.invoke(state)

    result = dict(state)
    for update in studio_graph.stream(state, stream_mode="updates"):
        for node, output in update.items():
            if isinstance(output, dict):
                result.update(output)
                on_step(node, output)
    return result
