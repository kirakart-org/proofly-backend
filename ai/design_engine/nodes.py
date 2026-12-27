"""LangGraph nodes for the Studio design generation graph."""

from ai.design_engine import ai_client
from ai.design_engine.archetypes import ARCHETYPES
from ai.design_engine.contract import get_component, load_contract, variant_ids
from ai.design_engine.converter import convert_generation_state
from ai.design_engine.prompts import DESIGN_DIRECTOR_PROMPT, LAYOUT_COMPOSER_PROMPT
from ai.design_engine.repair import RepairLog, repair_direction, repair_layout
from ai.design_engine.rules import allowed_components, rule_direction, rule_layout, variant_issue
from ai.design_engine.schemas import THEME_FIELDS, DesignDirection, DesignDirectorInput, DesignSpecification, LayoutComposition, theme_options
from ai.design_engine.signals import build_director_input, build_signals
from ai.design_engine.validator import validate_studio_data


def _ask(prompt: str, payload: dict, path: str, log: RepairLog) -> dict | None:
    try:
        return ai_client.request_json(prompt, payload)
    except Exception as exc:  # Fall back to deterministic rules when the model is unavailable.
        log.add(path, type(exc).__name__, "rule-based design", "design model call failed")
        return None


def _repairs(state: dict, log: RepairLog) -> list[dict]:
    return [*(state.get("design_repairs") or []), *(r.model_dump() for r in log)]


def design_director_node(state: dict) -> dict:
    director = build_director_input(state)
    signals = build_signals(state, director)
    baseline = rule_direction(director, signals)
    log = RepairLog()

    raw: dict | None = None
    if not ai_client.mock_mode():
        raw = _ask(DESIGN_DIRECTOR_PROMPT, {
            "input": director.model_dump(),
            "signals": signals.summary(),
            "archetypes": {a.name: {"description": a.description, "compatible_tokens": a.theme} for a in ARCHETYPES.values()},
            "allowed": {field: theme_options(field) for field in THEME_FIELDS if field != "accent"},
            "suggested": baseline.model_dump(),
        }, "direction", log)

    direction = repair_direction(raw if raw is not None else baseline.model_dump(), director, signals, log)
    return {
        "design_input": director.model_dump(),
        "design_direction": direction.model_dump(),
        "design_source": "ai" if raw is not None else "rules",
        "design_repairs": [r.model_dump() for r in log],
        "studio_status": "direction_ready",
    }


def _section_options(signals) -> dict:
    options = {}
    for kind in ["navbar", *signals.content_order, "footer"]:
        components = {}
        for component in allowed_components(kind, signals.sections.get(kind)):
            descriptions = {v["id"]: v.get("description", "") for v in get_component(component)["variants"]}
            components[component] = {
                v: descriptions[v] for v in variant_ids(component) if variant_issue(kind, component, v, signals) is None
            }
        item = signals.sections.get(kind)
        options[kind] = {
            "components": components,
            "items": item.count if item else 0,
            "images": item.images if item else 0,
            "has_image": item.has_image if item else False,
        }
    return options


def layout_composer_node(state: dict) -> dict:
    director = DesignDirectorInput.model_validate(state["design_input"])
    direction = DesignDirection.model_validate(state["design_direction"])
    signals = build_signals(state, director)
    baseline = rule_layout(director, direction, signals)
    log = RepairLog()

    raw: dict | None = None
    if not ai_client.mock_mode():
        raw = _ask(LAYOUT_COMPOSER_PROMPT, {
            "direction": direction.model_dump(),
            "preferences": director.preferences.model_dump(),
            "target_audience": director.target_audience,
            "business_objective": director.business_objective,
            "signals": signals.summary(),
            "sections": _section_options(signals),
            "allowed": load_contract()["sectionBase"],
            "suggested": baseline.model_dump(),
        }, "layout", log)

    layout = repair_layout(raw if raw is not None else baseline.model_dump(), director, direction, signals, log)
    source = "ai" if raw is not None or state.get("design_source") == "ai" else "rules"
    return {
        "layout_composition": layout.model_dump(),
        "design_source": source,
        "design_repairs": _repairs(state, log),
        "studio_status": "layout_ready",
    }


def studio_conversion_node(state: dict) -> dict:
    direction = DesignDirection.model_validate(state["design_direction"])
    layout = LayoutComposition.model_validate(state["layout_composition"])
    result = convert_generation_state(
        state,
        design={"preset": ARCHETYPES[direction.archetype].preset, "theme": direction.theme()},
        layout=[s.model_dump() for s in layout.sections],
    )
    return {
        "studio_data": result.unwrap(),
        "studio_warnings": [w.to_dict() for w in result.warnings],
        "unmapped_links": result.unmapped_links,
        "studio_status": "converted",
    }


def studio_validation_node(state: dict) -> dict:
    spec = DesignSpecification(
        contract_version=load_contract()["version"],
        source=state.get("design_source", "rules"),
        direction=state["design_direction"],
        layout=state["layout_composition"],
        repairs=state.get("design_repairs") or [],
    )
    data = state["studio_data"]
    report = validate_studio_data(data, state["business_context"])
    if not report.is_valid:
        raise ValueError("Studio validation failed: " + "; ".join(str(e) for e in report.errors))

    for token, value in spec.direction.theme().items():
        if data["root"]["props"][token] != value:
            raise ValueError(f"Studio output does not apply the chosen {token}.")
    applied = [(s["type"], s["props"]["variant"], s["props"]["tone"], s["props"]["spacing"]) for s in data["content"]]
    planned = [(s.component, s.variant, s.tone, s.spacing) for s in spec.layout.sections]
    if applied != planned:
        raise ValueError("Studio output does not match the composed layout.")

    return {"design_specification": spec.model_dump(), "studio_status": "completed"}
