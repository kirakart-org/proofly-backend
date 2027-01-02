import copy
import importlib
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import types as types_module
from pathlib import Path

import pytest

from ai.design_engine import (
    ConversionError,
    convert_generation_state,
    convert_to_studio_data,
    load_contract,
    validate_studio_data,
)
from ai.design_engine.contract import CONTRACT_PATH, component_names, variant_ids
from ai.design_engine.design import PRESETS
from tests.design_engine_fixtures import (
    agency_content,
    agency_context,
    bakery_content,
    bakery_context,
    content_for,
    items,
    mock_context,
    photographer_content,
    photographer_context,
)

GOLDEN = Path(__file__).parent / "fixtures" / "design_engine_bakery.studio.json"
FRONTEND = Path(
    os.getenv("PROOFLYNK_FRONTEND_DIR")
    or Path(__file__).resolve().parents[3] / "FRONTEND" / "proofly-frontend"
)


def sections(data: dict) -> dict[str, dict]:
    return {s["props"]["anchor"]: s["props"] for s in data["content"]}


def types(data: dict) -> list[str]:
    return [s["type"] for s in data["content"]]


def codes(issues) -> set[str]:
    return {i.code for i in issues}


def assert_registered(data: dict) -> None:
    for section in data["content"]:
        assert section["type"] in component_names()
        assert section["props"]["variant"] in variant_ids(section["type"])


def assert_no_sample_content(data: dict) -> None:
    blob = json.dumps(data)
    for sample in ("Daily Crumb", "Brookhaven", "Country Sourdough", "Maya Collins", "Send enquiry", "Explore"):
        assert sample not in blob


def test_bakery_conversion():
    ctx = bakery_context()
    result = convert_to_studio_data(bakery_content(ctx), ctx)
    data = result.unwrap()
    s = sections(data)

    assert result.preset == "bakery"
    assert types(data) == ["Navbar", "Hero", "ProductGrid", "BrandStory", "Testimonials", "ContactSection", "Footer"]
    assert data["root"]["props"]["palette"] == "hearth"
    assert data["root"]["props"]["accent"] == "#a76b21"
    assert s["home"]["title"] == "Bread worth waking up for"
    assert s["home"]["image"] == ctx["brand"]["cover_url"]
    assert s["home"]["primaryCta"] == {"label": "See our bakes", "href": "#products"}
    assert s["home"]["secondaryCta"] == {"label": "Get in touch", "href": "#contact"}
    assert s["home"]["highlights"] == [] and s["home"]["badge"] == ""
    assert [p["price"] for p in s["products"]["products"]] == ["₹220", "₹95.50", ""]
    assert s["products"]["products"][0]["tag"] == "Breads"
    assert s["reviews"]["testimonials"][1] == {
        "quote": "Lovely brownies.", "name": "Kiran Shah", "role": "", "avatar": "", "rating": 0,
    }
    assert s["contact"]["email"] == "hello@flourandfern.in"
    assert s["contact"]["phone"] == "+91 98450 12345"
    assert s["contact"]["address"] == "12 100 Feet Road, Bengaluru"
    assert s["contact"]["showForm"] is True
    assert s["contact"]["submitLabel"] == "Send Enquiry"
    assert s["top"]["brand"] == s["footer"]["brand"] == "Flour & Fern"
    assert s["footer"]["socials"] == [
        {"label": "Instagram", "href": "https://www.instagram.com/flourandfern"},
        {"label": "Facebook", "href": "https://facebook.com/flourandfern"},
    ]
    assert_registered(data)
    assert_no_sample_content(data)


def test_photographer_conversion():
    ctx = photographer_context()
    result = convert_to_studio_data(photographer_content(ctx), {"business_context": ctx})
    data = result.unwrap()
    s = sections(data)

    assert result.preset == "photographer"
    assert types(data) == ["Navbar", "Hero", "ImageGallery", "ProductGrid", "BrandStory", "Testimonials", "ContactSection", "Footer"]
    assert s["top"]["variant"] == "transparent" and s["home"]["variant"] == "fullscreen"
    assert s["home"]["primaryCta"]["href"] == "#portfolio"
    assert s["portfolio"]["images"][0] == {"image": ctx["portfolio"][0]["image_url"], "caption": "Backwater Vows"}
    assert s["services"]["products"][0]["price"] == "₹85,000"
    assert s["services"]["products"][0]["tag"] == "Package"
    assert s["services"]["products"][1]["tag"] == ""
    assert s["reviews"]["variant"] == "carousel"
    assert s["contact"]["phone"] == ""
    assert s["contact"]["showForm"] is True
    assert s["contact"]["submitLabel"] == "Send Enquiry"
    assert {"label": "Website", "href": "https://meeralens.com"} in s["footer"]["socials"]
    assert_registered(data)
    assert_no_sample_content(data)


def test_agency_conversion():
    ctx = agency_context()
    result = convert_to_studio_data(agency_content(ctx), ctx)
    data = result.unwrap()
    s = sections(data)

    assert result.preset == "agency"
    assert data["root"]["props"]["palette"] == "volt"
    assert data["root"]["props"]["accent"] == "#3366ff"
    assert s["top"]["variant"] == "announcement" and s["top"]["announcement"] == "Digital Agency"
    assert s["services"]["variant"] == "three-column"
    assert [p["name"] for p in s["services"]["products"]] == ["Brand Identity", "Web Design", "SEO"]
    assert s["services"]["products"][0]["price"] == "$4,000"
    assert s["home"]["primaryCta"]["href"] == "#contact"
    assert s["home"]["secondaryCta"]["href"] == "#services"
    assert s["portfolio"]["variant"] == "grid"
    assert result.unmapped_links == [
        {"kind": "portfolio", "id": 61, "field": "project_url", "url": "https://lumen.example/case"}
    ]
    assert_registered(data)
    assert_no_sample_content(data)


def test_missing_images_and_contact_details():
    ctx = photographer_context()
    ctx["brand"]["cover_url"] = None
    ctx["contact"] = {"email": None, "phone": "", "address": None}
    ctx["social_links"] = {}
    for key in ("services", "portfolio"):
        for record in ctx[key]:
            record["image_url"] = None
    ctx["services"][0]["image_url"] = "javascript:alert(1)"

    result = convert_to_studio_data(photographer_content(ctx), ctx)
    data = result.unwrap()
    s = sections(data)

    assert "ContactSection" in types(data)
    assert "ImageGallery" not in types(data)
    assert s["home"]["image"] == "" and s["home"]["variant"] == "centered"
    assert s["top"]["variant"] == "classic"
    assert s["top"]["cta"] == {"label": "Contact us", "href": "#contact"}
    assert s["about"]["image"] == "" and s["about"]["variant"] == "split"
    assert s["services"]["variant"] == "menu"
    assert all(p["image"] == "" for p in s["services"]["products"])
    assert s["footer"]["socials"] == []
    assert s["contact"]["email"] == ""
    assert s["contact"]["phone"] == ""
    assert s["contact"]["address"] == ""
    assert s["contact"]["showForm"] is True
    assert s["contact"]["submitLabel"] == "Send Enquiry"
    assert {"missing_image", "missing_contact", "invalid_image_url"} <= codes(result.warnings)


def test_generated_contact_form_with_and_without_contact_details():
    with_contact = bakery_context()
    generated = convert_to_studio_data(bakery_content(with_contact), with_contact).unwrap()
    contact = sections(generated)["contact"]
    assert contact["email"] == "hello@flourandfern.in"
    assert contact["phone"] == "+91 98450 12345"
    assert contact["address"] == "12 100 Feet Road, Bengaluru"
    assert contact["showForm"] is True
    assert contact["submitLabel"] == "Send Enquiry"
    assert validate_studio_data(generated, with_contact).is_valid

    without_contact = photographer_context()
    without_contact["contact"] = {"email": None, "phone": None, "address": None}
    form_only = convert_to_studio_data(photographer_content(without_contact), without_contact).unwrap()
    contact = sections(form_only)["contact"]
    assert (contact["email"], contact["phone"], contact["address"]) == ("", "", "")
    assert contact["showForm"] is True
    assert contact["submitLabel"] == "Send Enquiry"
    assert validate_studio_data(form_only, without_contact).is_valid

    published_without_form = copy.deepcopy(generated)
    published_contact = next(section for section in published_without_form["content"] if section["type"] == "ContactSection")
    published_contact["props"]["showForm"] = False
    published_contact["props"]["submitLabel"] = ""
    assert validate_studio_data(published_without_form, with_contact).is_valid


def test_partial_contact_details_are_not_filled():
    ctx = bakery_context()
    ctx["contact"] = {"email": None, "phone": "+91 98450 12345", "address": None}
    content = content_for(ctx, [{"type": "hero"}, {"type": "contact"}])
    content["sections"][1]["contact_items"] = [{"label": "Email", "value": "fake@nowhere.com", "type": "email"}]
    contact = sections(convert_to_studio_data(content, ctx).unwrap())["contact"]
    assert (contact["email"], contact["phone"], contact["address"], contact["hours"]) == ("", "+91 98450 12345", "", "")
    assert contact["showForm"] is True
    assert contact["submitLabel"] == "Send Enquiry"


def test_empty_product_and_testimonial_lists():
    ctx = bakery_context()
    content = content_for(ctx, [
        {"type": "hero", "headline": "Hello", "primary_cta": {"label": "Shop", "action": "scroll_to_products"}},
        {"type": "products", "headline": "Products", "items": []},
        {"type": "testimonials", "headline": "Reviews", "items": []},
    ])
    result = convert_to_studio_data(content, ctx)
    data = result.unwrap()
    assert types(data) == ["Navbar", "Hero", "Footer"]
    assert sections(data)["home"]["primaryCta"] == {"label": "", "href": ""}
    assert [w.code for w in result.warnings].count("empty_section") == 2


def test_fabricated_records_are_ignored():
    ctx = bakery_context()
    content = content_for(ctx, [
        {"type": "hero", "primary_cta": {"label": "Visit", "action": "contact", "url": "https://evil.example"}},
        {"type": "shop", "items": [
            {"id": 1, "title": "Fake", "price": 1, "image_url": "https://evil.example/x.jpg"},
            {"id": 999, "title": "Invented cake", "price": 500},
        ]},
        {"type": "feedback", "items": [{"id": 500, "title": "Nobody"}]},
        {"type": "contact"},
    ])
    result = convert_to_studio_data(content, ctx)
    s = sections(result.unwrap())
    assert s["products"]["products"] == [{
        "name": "Millet Loaf", "description": "Ragi and wheat loaf.", "price": "₹220",
        "tag": "Breads", "image": ctx["products"][0]["image_url"],
    }]
    assert "reviews" not in s
    assert s["home"]["primaryCta"]["href"] == "#contact"
    assert {"unverified_item", "untrusted_cta"} <= codes(result.warnings)


def test_unknown_section_type():
    ctx = bakery_context()
    content = content_for(ctx, [{"type": "hero"}, {"type": "pricing_table"}])
    result = convert_to_studio_data(content, ctx)
    assert not result.is_valid
    error = result.errors[0]
    assert error.code == "unknown_section_type"
    assert error.path == "generated_content.sections[1].type"
    assert "pricing_table" in error.message
    with pytest.raises(ConversionError):
        result.unwrap()

    data = convert_to_studio_data(bakery_content(ctx), ctx).unwrap()
    data["content"][2]["type"] = "PricingTable"
    report = validate_studio_data(data, ctx)
    assert "unknown_component" in report.codes()
    assert "ProductGrid" in next(e.message for e in report.errors if e.code == "unknown_component")


def test_invalid_variants():
    ctx = bakery_context()
    content = bakery_content(ctx)

    result = convert_to_studio_data(content, ctx, design={"variants": {"Hero": "cinematic", "Carousel": "x"}})
    assert codes(result.errors) == {"invalid_variant", "unknown_component"}
    message = next(e.message for e in result.errors if e.code == "invalid_variant")
    assert "cinematic" in message and "fullscreen" in message

    data = convert_to_studio_data(content, ctx).unwrap()
    data["content"][1]["props"]["variant"] = "parallax"
    report = validate_studio_data(data)
    assert report.codes() == ["invalid_variant"]
    assert report.errors[0].path == "content[1].props.variant"

    override = convert_to_studio_data(content, ctx, design={"variants": {"Hero": "editorial", "products": "masonry"}})
    s = sections(override.unwrap())
    assert s["home"]["variant"] == "editorial" and s["products"]["variant"] == "masonry"


def test_invalid_theme_tokens():
    ctx = bakery_context()
    content = bakery_content(ctx)
    result = convert_to_studio_data(content, ctx, design={"theme": {"palette": "neon", "accent": "red", "font": "x"}})
    assert [e.code for e in result.errors] == ["invalid_theme_token", "invalid_theme_token", "unknown_theme_token"]

    data = convert_to_studio_data(content, ctx).unwrap()
    data["root"]["props"]["typography"] = "comic"
    data["content"][1]["props"]["tone"] = "loud"
    assert validate_studio_data(data).codes() == ["invalid_theme_token", "invalid_theme_token"]


def test_validator_reports_structural_problems():
    ctx = bakery_context()
    data = convert_to_studio_data(bakery_content(ctx), ctx).unwrap()
    hero = data["content"][1]["props"]
    hero["title"] = ""
    hero["primaryCta"] = {"label": "Go", "href": "javascript:alert(1)"}
    hero["secondaryCta"] = {"label": "Go", "href": "#missing"}
    hero["image"] = "ftp://cdn.test/a.jpg"
    del hero["badge"]
    hero["extra"] = 1
    data["content"][2]["props"]["products"][0]["price"] = "₹1"
    data["content"][-2]["props"]["email"] = "other@example.org"
    data["content"][0], data["content"][-1] = data["content"][-1], data["content"][0]

    report = validate_studio_data(data, ctx)
    assert {
        "required_property", "invalid_link", "broken_anchor", "invalid_image_url", "missing_property",
        "unknown_property", "unverified_item", "unverified_contact", "invalid_order",
    } <= set(report.codes())


def test_missing_business_data():
    ctx = bakery_context()
    content = bakery_content(ctx)
    assert codes(convert_to_studio_data(content, {}).errors) == {"missing_business_data"}
    assert validate_studio_data({}, {}).codes() == ["missing_business_data"]
    other = {**ctx, "business_name": "Someone Else"}
    assert codes(convert_to_studio_data(content, other).errors) == {"business_mismatch"}
    assert codes(convert_to_studio_data({"sections": []}, ctx).errors) == {"invalid_content"}


def test_presets_only_use_registered_values():
    from ai.design_engine.aliases import KIND_COMPONENTS

    contract = load_contract()
    for preset in PRESETS.values():
        assert set(preset.theme) == set(contract["theme"])
        for key, value in preset.theme.items():
            options = contract["theme"][key].get("options")
            assert options is None or value in options
        assert set(preset.variants) == set(KIND_COMPONENTS)
        for kind, variant in preset.variants.items():
            assert variant in variant_ids(KIND_COMPONENTS[kind])
        assert set(preset.tones.values()) <= set(contract["sectionBase"]["tone"])
        assert preset.spacing in contract["sectionBase"]["spacing"]


def test_conversion_is_deterministic_and_does_not_mutate_inputs():
    ctx = agency_context()
    content = agency_content(ctx)
    before = copy.deepcopy((content, ctx))
    first = convert_to_studio_data(content, ctx).unwrap()
    second = convert_to_studio_data(content, ctx).unwrap()
    assert json.dumps(first) == json.dumps(second)
    assert (content, ctx) == before


def _assert_shape(value, spec, path):
    kind = spec["type"]
    expected = {"string": str, "enum": str, "boolean": bool, "number": (int, float), "object": dict, "array": list}[kind]
    assert isinstance(value, expected), path
    if kind == "enum":
        assert value in spec["options"], path
    if kind == "object":
        assert list(value) == list(spec["properties"]), path
        for key, child in spec["properties"].items():
            _assert_shape(value[key], child, f"{path}.{key}")
    if kind == "array":
        for i, item in enumerate(value):
            _assert_shape(item, spec["items"], f"{path}[{i}]")


def test_exact_studio_data_compatibility():
    contract = load_contract()
    for make_ctx, make_content in (
        (bakery_context, bakery_content),
        (photographer_context, photographer_content),
        (agency_context, agency_content),
    ):
        ctx = make_ctx()
        data = json.loads(json.dumps(convert_to_studio_data(make_content(ctx), ctx).unwrap()))
        assert list(data) == ["root", "content", "zones"]
        assert list(data["root"]) == ["props"] and data["zones"] == {}
        assert list(data["root"]["props"]) == list(contract["root"]["properties"])
        for key, spec in contract["root"]["properties"].items():
            _assert_shape(data["root"]["props"][key], spec, f"root.{key}")
        for section in data["content"]:
            assert list(section) == ["type", "props"]
            props = contract["components"][section["type"]]["properties"]
            # normalizeStudioData emits default props in order followed by id.
            assert list(section["props"]) == [k for k in props if k != "id"] + ["id"]
            for key, spec in props.items():
                _assert_shape(section["props"][key], spec, f"{section['type']}.{key}")

    ctx = bakery_context()
    data = convert_to_studio_data(bakery_content(ctx), ctx).unwrap()
    assert data == json.loads(GOLDEN.read_text(encoding="utf-8"))


def _run_frontend(*args: str) -> subprocess.CompletedProcess:
    script = FRONTEND / "scripts" / "studio-contract.mjs"
    node = shutil.which("node")
    if not node or not script.exists() or not (FRONTEND / "node_modules" / "vite").exists():
        pytest.skip("Frontend checkout is not available.")
    return subprocess.run([node, str(script), *args], cwd=FRONTEND, capture_output=True, text=True, encoding="utf-8", timeout=120)


def test_contract_matches_frontend_registry():
    result = _run_frontend("--check", str(CONTRACT_PATH))
    assert result.returncode == 0, result.stderr


def _mock_pipeline(monkeypatch):
    """Return the website builder pipeline running with AI_MOCK_MODE enabled."""

    def no_llm(*_args, **_kwargs):
        raise AssertionError("LLM must not be called in AI_MOCK_MODE")

    if importlib.util.find_spec("langchain_groq") is None:
        stub = types_module.ModuleType("ai.website_builder.services.llm_service")
        stub.get_groq_model = no_llm
        monkeypatch.setitem(sys.modules, stub.__name__, stub)

    nodes = [
        importlib.import_module(f"ai.website_builder.graph.nodes.{name}")
        for name in ("business_analysis", "website_planner", "website_content_generator")
    ]
    for module in nodes:
        monkeypatch.setattr(module, "AI_MOCK_MODE", True)
        monkeypatch.setattr(module, "get_groq_model", no_llm)

    if importlib.util.find_spec("langgraph") is not None:
        from ai.website_builder.graph.workflow import run_website_builder

        return run_website_builder

    def run_nodes(initial_state: dict) -> dict:
        state = dict(initial_state)
        for module in nodes:
            state.update(getattr(module, f"{module.__name__.rsplit('.', 1)[1]}_node")(state))
        return state

    return run_nodes


def test_mock_mode_pipeline_converts_to_importable_studio_data(monkeypatch, tmp_path):
    run_website_builder = _mock_pipeline(monkeypatch)
    ctx = mock_context()
    state = run_website_builder({
        "user_id": 1, "business_id": ctx["business_id"], "business_context": ctx,
        "generation_status": "initialized", "retry_count": 0, "validation_errors": [],
    })
    assert state["generation_status"] == "content_validated"

    result = convert_generation_state(state)
    data = result.unwrap()
    s = sections(data)
    assert types(data) == ["Navbar", "Hero", "ProductGrid", "ContactSection", "Footer"]
    assert s["home"]["title"] == "Green Basket"
    assert [p["name"] for p in s["products"]["products"]] == ["Fresh Apples", "Basmati Rice", "Paneer"]
    assert s["products"]["products"][2]["image"] == ""
    assert s["contact"]["email"] == "orders@greenbasket.in"
    assert s["contact"]["showForm"] is True
    assert s["contact"]["submitLabel"] == "Send Enquiry"
    assert_no_sample_content(data)

    files = []
    outputs = {"mock": data}
    for name, make_ctx, make_content in (
        ("bakery", bakery_context, bakery_content),
        ("photographer", photographer_context, photographer_content),
        ("agency", agency_context, agency_content),
    ):
        c = make_ctx()
        outputs[name] = convert_to_studio_data(make_content(c), c).unwrap()
    for name, output in outputs.items():
        path = tmp_path / f"{name}.json"
        path.write_text(json.dumps(output), encoding="utf-8")
        files.append(str(path))

    fixture = FRONTEND / "src" / "studio" / "contract" / "fixtures" / "mock-studio-data.json"
    if fixture.exists():
        assert data == json.loads(fixture.read_text(encoding="utf-8"))

    check = _run_frontend("--verify", *files)
    assert check.returncode == 0, check.stderr
    assert check.stdout.count("Compatible StudioData") == len(files)


def test_unvalidated_state_is_rejected():
    result = convert_generation_state({"generation_status": "plan_generated", "business_context": bakery_context()})
    assert codes(result.errors) == {"unvalidated_content"}


def test_plan_priority_orders_sections():
    ctx = agency_context()
    content = content_for(ctx, [
        {"type": "about", "description": "About us"},
        {"type": "services", "items": items(ctx["services"])},
        {"type": "contact"},
        {"type": "hero"},
    ])
    plan = {"sections": [{"type": "services", "priority": 2}, {"type": "about", "priority": 3}]}
    data = convert_to_studio_data(content, ctx, website_plan=plan).unwrap()
    assert types(data) == ["Navbar", "Hero", "ProductGrid", "BrandStory", "ContactSection", "Footer"]
