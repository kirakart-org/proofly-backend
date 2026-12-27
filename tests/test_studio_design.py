import copy
import importlib
import importlib.util
import itertools
import json
import sys
import types

import pytest
from pydantic import ValidationError

from ai.design_engine import ai_client, validate_studio_data
from ai.design_engine.archetypes import ARCHETYPES
from ai.design_engine.contract import load_contract, variant_ids
from ai.design_engine.converter import ConversionError
from ai.design_engine.nodes import design_director_node, layout_composer_node, studio_conversion_node, studio_validation_node
from ai.design_engine.schemas import DesignDirection, DesignSpecification, SectionLayout, theme_options
from ai.website_builder import config
from tests.design_engine_fixtures import mock_context
from tests.studio_design_fixtures import SCENARIOS, artisan_bakery, digital_agency, freelancer, luxury_photographer, restaurant


def _no_llm(*_args, **_kwargs):
    raise AssertionError("LLM must not be called in mock mode")


@pytest.fixture(autouse=True)
def mock_mode(monkeypatch):
    monkeypatch.setattr(config, "AI_MOCK_MODE", True)
    monkeypatch.setattr(ai_client, "request_json", _no_llm)


@pytest.fixture
def studio(monkeypatch):
    if importlib.util.find_spec("langchain_groq") is None:
        stub = types.ModuleType("ai.website_builder.services.llm_service")
        stub.get_groq_model = _no_llm
        monkeypatch.setitem(sys.modules, stub.__name__, stub)
    for name in ("business_analysis", "website_planner", "website_content_generator"):
        module = importlib.import_module(f"ai.website_builder.graph.nodes.{name}")
        monkeypatch.setattr(module, "AI_MOCK_MODE", True)
        monkeypatch.setattr(module, "get_groq_model", _no_llm)
    if importlib.util.find_spec("langgraph") is None:
        pytest.skip("langgraph is not installed")
    return importlib.import_module("ai.design_engine.graph")


def design(state: dict) -> dict:
    state = copy.deepcopy(state)
    for node in (design_director_node, layout_composer_node, studio_conversion_node, studio_validation_node):
        state.update(node(state))
    return state


def layout_of(result: dict) -> dict[str, dict]:
    return {s["kind"]: s for s in result["design_specification"]["layout"]["sections"]}


def order_of(result: dict) -> list[str]:
    return [s["kind"] for s in result["design_specification"]["layout"]["sections"]]


def direction_of(result: dict) -> dict:
    return result["design_specification"]["direction"]


def assert_valid(result: dict) -> None:
    assert result["studio_status"] == "completed"
    spec = DesignSpecification.model_validate(result["design_specification"])
    assert spec.contract_version == load_contract()["version"]
    assert validate_studio_data(result["studio_data"], result["business_context"]).is_valid
    for section in result["studio_data"]["content"]:
        assert section["props"]["variant"] in variant_ids(section["type"])


def test_artisan_bakery():
    result = design(artisan_bakery())
    assert_valid(result)
    d, l = direction_of(result), layout_of(result)
    assert d["archetype"] == "artisan_warm"
    assert d["palette"] == "hearth" and d["image_treatment"] == "warm"
    assert d["accent"] == "#a76b21"
    assert order_of(result)[2] == "products"
    assert l["hero"]["variant"] in ARCHETYPES["artisan_warm"].variants["Hero"]
    assert l["portfolio"]["component"] == "ImageGallery"


def test_luxury_photographer():
    result = design(luxury_photographer())
    assert_valid(result)
    d, l = direction_of(result), layout_of(result)
    assert d["archetype"] == "cinematic_luxury"
    assert d["palette"] == "noir" and d["density"] == "airy" and d["layout_width"] == "wide"
    assert l["hero"]["variant"] == "fullscreen"
    assert l["portfolio"]["variant"] == "masonry"
    assert order_of(result)[2] == "portfolio"
    assert l["hero"]["spacing"] == "spacious"


def test_digital_agency():
    result = design(digital_agency())
    assert_valid(result)
    d, l = direction_of(result), layout_of(result)
    assert d["archetype"] == "bold_studio"
    assert d["typography"] == "bold" and d["accent"] == "#3366ff"
    assert order_of(result)[2] == "services"
    assert l["services"]["component"] == "ProductGrid"
    assert l["portfolio"]["component"] == "ProductGrid"
    portfolio = next(s for s in result["studio_data"]["content"] if s["props"]["anchor"] == "portfolio")
    assert portfolio["props"]["products"][0]["name"] == "Lumen Rebrand"
    assert portfolio["props"]["products"][0]["price"] == ""


def test_restaurant():
    result = design(restaurant())
    assert_valid(result)
    d, l = direction_of(result), layout_of(result)
    assert d["archetype"] == "culinary_classic"
    assert d["typography"] == "classic"
    assert l["products"]["variant"] == "menu"
    assert order_of(result)[2] == "products"
    assert l["portfolio"]["variant"] in ("mosaic", "filmstrip", "grid")


def test_freelancer():
    result = design(freelancer())
    assert_valid(result)
    d, l = direction_of(result), layout_of(result)
    assert d["archetype"] == "independent_craft"
    assert d["layout_width"] == "narrow"
    assert order_of(result)[2] == "about"
    assert l["services"]["component"] == "BrandStory"
    assert l["services"]["variant"] != l["about"]["variant"]
    services = next(s for s in result["studio_data"]["content"] if s["props"]["anchor"] == "services")
    assert [v["title"] for v in services["props"]["values"]] == ["UX Writing", "Voice Guidelines"]
    assert l["contact"]["variant"] == "centered"


def test_scenarios_produce_distinct_layouts():
    results = {name: design(make()) for name, make in SCENARIOS.items()}
    assert len({direction_of(r)["archetype"] for r in results.values()}) == len(results)
    assert len({layout_of(r)["hero"]["variant"] for r in results.values()}) >= 4
    assert len({layout_of(r)["navbar"]["variant"] for r in results.values()}) >= 3

    for (a_name, a), (b_name, b) in itertools.combinations(results.items(), 2):
        la, lb = layout_of(a), layout_of(b)
        shared = set(la) & set(lb)
        differing = [k for k in shared if (la[k]["component"], la[k]["variant"]) != (lb[k]["component"], lb[k]["variant"])]
        assert len(differing) >= len(shared) // 2, (a_name, b_name, differing)
        da, db = direction_of(a), direction_of(b)
        structural = [k for k in ("typography", "corners", "density", "layout_width", "image_treatment") if da[k] != db[k]]
        assert len(structural) >= 2, (a_name, b_name, structural)


def test_scenario_outputs_are_frontend_compatible(tmp_path):
    from tests.test_design_engine import _run_frontend

    files = []
    for name, make in SCENARIOS.items():
        path = tmp_path / f"{name}.json"
        path.write_text(json.dumps(design(make())["studio_data"]), encoding="utf-8")
        files.append(str(path))
    check = _run_frontend("--verify", *files)
    assert check.returncode == 0, check.stderr


def test_same_industry_varies_with_content_and_identity():
    layouts = set()
    for i in range(8):
        state = artisan_bakery()
        ctx = state["business_context"]
        ctx["business_id"] = 500 + i
        ctx["business_name"] = f"Bakery {i}"
        state["generated_content"]["business_name"] = ctx["business_name"]
        result = design(state)
        assert_valid(result)
        assert direction_of(result)["archetype"] == "artisan_warm"
        layouts.add(tuple((s["kind"], s["variant"]) for s in result["design_specification"]["layout"]["sections"]))
    assert len(layouts) > 1


def test_content_volume_changes_layout():
    state = restaurant()
    products = next(s for s in state["generated_content"]["sections"] if s["type"] == "products")
    products["items"] = products["items"][:2]
    gallery = next(s for s in state["generated_content"]["sections"] if s["type"] == "portfolio")
    gallery["items"] = gallery["items"][:2]
    reviews = next(s for s in state["generated_content"]["sections"] if s["type"] == "testimonials")
    reviews["items"] = reviews["items"][:1]
    l = layout_of(design(state))
    assert l["portfolio"]["variant"] in ("grid", "collage")
    assert l["testimonials"]["variant"] in ("spotlight", "quote")
    assert l["products"]["columns"] == "2"


def test_missing_images_use_text_first_layouts():
    state = luxury_photographer()
    ctx = state["business_context"]
    ctx["brand"]["cover_url"] = None
    for key in ("services", "portfolio"):
        for record in ctx[key]:
            record["image_url"] = None
    result = design(state)
    assert_valid(result)
    l = layout_of(result)
    assert "portfolio" not in l
    assert l["hero"]["variant"] == "centered"
    assert l["navbar"]["variant"] != "transparent"
    assert l["services"]["variant"] == "menu"
    assert l["contact"]["variant"] == "centered"


def test_user_preferences_are_applied():
    state = artisan_bakery()
    state["generation_preferences"] = {
        "design_style": "minimal",
        "palette": "coastal",
        "typography": "modern",
        "variants": {"Hero": "split"},
        "section_order": ["testimonials", "about"],
    }
    result = design(state)
    assert_valid(result)
    d, l = direction_of(result), layout_of(result)
    assert d["palette"] == "coastal" and d["typography"] == "modern"
    assert l["hero"]["variant"] == "split"
    assert order_of(result)[2:4] == ["testimonials", "about"]
    assert result["design_input"]["preferences"]["style"] == "minimal"


def test_invalid_preferences_are_ignored():
    state = freelancer()
    state["generation_preferences"] = {"palette": "neon", "variants": {"Hero": "parallax"}, "archetype": "unknown"}
    result = design(state)
    assert_valid(result)
    paths = {r["path"] for r in result["design_specification"]["repairs"]}
    assert {"preferences.theme.palette", "preferences.variants.hero", "preferences.archetype"} <= paths


def test_mock_mode_is_deterministic():
    first, second = design(digital_agency()), design(digital_agency())
    assert json.dumps(first["studio_data"]) == json.dumps(second["studio_data"])
    assert first["design_specification"] == second["design_specification"]
    assert first["design_specification"]["source"] == "rules"


def _live(monkeypatch, responses):
    calls = []

    def fake(prompt, payload):
        calls.append(payload)
        response = responses[len(calls) - 1]
        if isinstance(response, Exception):
            raise response
        return response

    monkeypatch.setattr(config, "AI_MOCK_MODE", False)
    monkeypatch.setattr(ai_client, "request_json", fake)
    return calls


def test_ai_decisions_are_used_when_valid(monkeypatch):
    calls = _live(monkeypatch, [
        {"archetype": "bold_studio", "palette": "coastal", "accent": "", "typography": "modern", "corners": "soft",
         "density": "regular", "layout_width": "wide", "image_treatment": "natural", "rationale": "A calm, modern studio."},
        {"sections": [
            {"kind": "navbar", "component": "Navbar", "variant": "classic", "tone": "base", "spacing": "regular"},
            {"kind": "hero", "component": "Hero", "variant": "split", "tone": "base", "spacing": "regular"},
            {"kind": "about", "component": "BrandStory", "variant": "reversed", "tone": "muted", "spacing": "regular"},
            {"kind": "portfolio", "component": "ImageGallery", "variant": "grid", "tone": "base", "spacing": "regular"},
            {"kind": "services", "component": "ProductGrid", "variant": "cards", "tone": "muted", "spacing": "regular", "columns": 3},
            {"kind": "testimonials", "component": "Testimonials", "variant": "spotlight", "tone": "inverse", "spacing": "spacious"},
            {"kind": "contact", "component": "ContactSection", "variant": "split", "tone": "base", "spacing": "regular"},
            {"kind": "footer", "component": "Footer", "variant": "columns", "tone": "inverse", "spacing": "compact"},
        ], "rationale": "Lead with the team story."},
    ])
    result = design(digital_agency())
    assert_valid(result)
    spec = result["design_specification"]
    assert spec["source"] == "ai" and spec["repairs"] == []
    assert spec["direction"]["palette"] == "coastal"
    assert order_of(result)[2:4] == ["about", "portfolio"]
    assert layout_of(result)["services"]["columns"] == "3"
    assert set(calls[0]["input"]) >= {"business_analysis", "business_category", "target_audience", "business_objective",
                                      "brand_personality", "existing_theme", "preferences", "available_presets"}
    assert calls[0]["allowed"]["palette"] == theme_options("palette")


def test_invalid_ai_decisions_are_repaired(monkeypatch):
    _live(monkeypatch, [
        {"archetype": "cyberpunk", "palette": "neon", "accent": "red", "typography": "Bold", "corners": "rounded",
         "density": "<script>alert(1)</script>", "layoutWidth": "wide", "image_treatment": "vivid",
         "rationale": "body { color: red; }", "css": ".hero{}"},
        {"sections": [
            {"kind": "hero", "component": "Hero", "variant": "cinematic", "tone": "loud", "spacing": "airy"},
            {"kind": "navbar", "component": "Navbar", "variant": "transparent", "tone": "base", "spacing": "regular"},
            {"kind": "testimonials", "component": "Testimonials", "variant": "carousel", "tone": "accent", "spacing": "regular"},
            {"kind": "services", "component": "PricingTable", "variant": "three_column", "tone": "accent", "spacing": "regular"},
            {"kind": "pricing", "component": "ProductGrid", "variant": "cards", "tone": "base", "spacing": "regular"},
            {"kind": "about", "component": "BrandStory", "variant": "split", "tone": "base", "spacing": "regular",
             "html": "<div>hi</div>"},
        ], "rationale": "const x = () => 1"},
    ])
    result = design(digital_agency())
    assert_valid(result)
    spec = result["design_specification"]
    d, l = spec["direction"], layout_of(result)
    assert d["archetype"] == "bold_studio"
    assert d["typography"] == "bold" and d["corners"] == "round" and d["layout_width"] == "wide"
    assert l["hero"]["variant"] == "fullscreen" and l["hero"]["spacing"] == "spacious"
    assert l["navbar"]["variant"] == "transparent"
    assert l["testimonials"]["variant"] != "carousel"
    assert l["services"]["component"] == "ProductGrid" and l["services"]["variant"] == "three-column"
    assert sum(s["tone"] == "accent" for s in l.values()) == 1
    assert set(l) == {"navbar", "hero", "services", "portfolio", "testimonials", "about", "contact", "footer"}
    blob = json.dumps(spec)
    for leaked in ("<script>", "alert(1)", "color: red", "<div>", "=>"):
        assert leaked not in blob
    assert len(spec["repairs"]) >= 10


def test_model_failure_falls_back_to_rules(monkeypatch):
    _live(monkeypatch, [RuntimeError("timeout"), RuntimeError("timeout")])
    result = design(restaurant())
    assert_valid(result)
    assert result["design_specification"]["source"] == "rules"
    assert [r["reason"] for r in result["design_specification"]["repairs"]] == ["design model call failed"] * 2


def test_schemas_reject_values_outside_the_contract():
    direction = direction_of(design(freelancer()))
    with pytest.raises(ValidationError):
        DesignDirection(**{**direction, "palette": "neon"})
    with pytest.raises(ValidationError):
        DesignDirection(**{**direction, "rationale": "<b>bold</b>"})
    with pytest.raises(ValidationError):
        SectionLayout(kind="hero", component="Hero", variant="masonry", tone="base", spacing="regular")
    with pytest.raises(ValidationError):
        SectionLayout(kind="hero", component="Footer", variant="columns", tone="base", spacing="regular")


def test_archetypes_only_reference_contract_values():
    contract = load_contract()
    for archetype in ARCHETYPES.values():
        for field, options in archetype.theme.items():
            assert set(options) <= set(theme_options(field)), (archetype.name, field)
        assert set(archetype.variants) == set(contract["components"])
        for component, variants in archetype.variants.items():
            assert set(variants) <= set(variant_ids(component)), (archetype.name, component)
        assert {archetype.emphasis_tone, archetype.footer_tone} <= set(contract["sectionBase"]["tone"])


def test_studio_graph_runs_end_to_end_in_mock_mode(studio):
    ctx = mock_context()
    initial = {"user_id": 1, "business_id": ctx["business_id"], "business_context": {"business_context": ctx}}
    before = copy.deepcopy(initial)
    result = studio.run_studio_generation(initial)
    assert initial == before
    assert result["generation_status"] == "content_validated"
    assert result["business_analysis"] and result["website_plan"]
    assert_valid(result)
    assert order_of(result) == ["navbar", "hero", "products", "about", "contact", "footer"]
    assert direction_of(result)["archetype"] == "modern_commerce"


@pytest.mark.parametrize("name", list(SCENARIOS))
def test_studio_graph_reuses_validated_content(studio, name):
    state = SCENARIOS[name]()
    result = studio.run_studio_generation(state)
    assert_valid(result)
    assert result["generated_content"] == state["generated_content"]
    assert result["design_specification"] == design(state)["design_specification"]


def test_studio_graph_rejects_unknown_sections(studio):
    state = freelancer()
    state["generated_content"]["sections"].append({"type": "pricing_table"})
    with pytest.raises(ConversionError):
        studio.run_studio_generation(state)


def test_production_graph_is_unchanged(studio):
    from ai.website_builder.graph.workflow import website_builder_graph

    nodes = set(website_builder_graph.get_graph().nodes) - {"__start__", "__end__"}
    assert nodes == {"business_analysis", "website_planner", "content_generation"}
    assert {"design_director", "layout_composer", "studio_conversion", "studio_validation"} <= set(studio.studio_graph.get_graph().nodes)
