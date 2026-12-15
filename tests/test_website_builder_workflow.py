from ai.website_builder.graph.workflow import (
    website_builder_graph,
)


def test_website_builder_graph_compiles():
    assert website_builder_graph is not None

    graph_structure = website_builder_graph.get_graph()

    node_names = set(graph_structure.nodes.keys())

    assert "business_analysis" in node_names
    assert "website_planner" in node_names
    assert "content_generation" in node_names