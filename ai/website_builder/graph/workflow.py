
from langgraph.graph import StateGraph, START, END

from ai.website_builder.graph.state import WebsiteGenerationState

from ai.website_builder.graph.nodes.business_analysis import (
    business_analysis_node,
)

from ai.website_builder.graph.nodes.website_planner import (
    website_planner_node,
)

from ai.website_builder.graph.nodes.website_content_generator import (
    website_content_generator_node,
)


def build_website_builder_graph():
    """
    Build the Prooflynk AI website generation workflow.
    """

    workflow = StateGraph(WebsiteGenerationState)

    # Register nodes
    workflow.add_node(
        "business_analysis",
        business_analysis_node,
    )

    workflow.add_node(
        "website_planner",
        website_planner_node,
    )

    workflow.add_node(
        "content_generation",
        website_content_generator_node,
    )

    # Define execution flow
    workflow.add_edge(
        START,
        "business_analysis",
    )

    workflow.add_edge(
        "business_analysis",
        "website_planner",
    )

    workflow.add_edge(
        "website_planner",
        "content_generation",
    )

    workflow.add_edge(
        "content_generation",
        END,
    )

    return workflow.compile()


# Compiled graph instance
website_builder_graph = build_website_builder_graph()


def run_website_builder(initial_state: dict) -> dict:
    """
    Execute the complete website generation workflow.
    """

    result = website_builder_graph.invoke(initial_state)

    return result
