"""Validates AI design decisions against the contract and repairs invalid values."""

import difflib
import re

from ai.design_engine.aliases import KIND_COMPONENTS, resolve_kind
from ai.design_engine.archetypes import ARCHETYPES
from ai.design_engine.contract import get_component, load_contract, variant_ids
from ai.design_engine.rules import (
    allowed_components,
    choose_variant,
    columns_for,
    resolve_archetype,
    rule_direction,
    rule_layout,
    variant_issue,
)
from ai.design_engine.safety import contains_code, plain_text, safe_repr
from ai.design_engine.sanitize import HEX_RE
from ai.design_engine.schemas import (
    THEME_FIELDS,
    DesignDirection,
    DesignDirectorInput,
    DesignRepair,
    LayoutComposition,
    SectionLayout,
    theme_options,
)
from ai.design_engine.signals import DesignSignals

SYNONYMS = {
    "palette": {"dark": "noir", "black": "noir", "warm": "hearth", "green": "sage", "blue": "coastal", "pink": "blush", "purple": "volt", "electric": "volt"},
    "typography": {"serif": "editorial", "sans": "modern", "sans-serif": "modern", "clean": "modern", "elegant": "classic", "heavy": "bold"},
    "corners": {"rounded": "round", "square": "sharp", "none": "sharp", "pill": "round", "medium": "soft"},
    "density": {"spacious": "airy", "loose": "airy", "tight": "compact", "dense": "compact", "normal": "regular", "medium": "regular"},
    "layout_width": {"full": "wide", "large": "wide", "medium": "standard", "small": "narrow", "normal": "standard"},
    "image_treatment": {"monochrome": "mono", "grayscale": "mono", "greyscale": "mono", "vibrant": "vivid", "none": "natural", "film": "warm"},
    "tone": {"default": "base", "light": "base", "subtle": "muted", "dark": "inverse", "contrast": "inverse", "brand": "accent", "primary": "accent"},
    "spacing": {"airy": "spacious", "large": "spacious", "tight": "compact", "small": "compact", "normal": "regular", "medium": "regular"},
    "variant": {"full-screen": "fullscreen", "3-column": "three-column", "2-column": "two-column", "center": "centered", "centre": "centered", "slider": "carousel", "list": "menu"},
}

DIRECTION_ALIASES = {
    "layout_width": ("layoutWidth", "layoutwidth"),
    "image_treatment": ("imageStyle", "image_style", "imagestyle"),
    "archetype": ("design_archetype",),
    "rationale": ("design_rationale",),
}


class RepairLog(list):
    def add(self, path: str, rejected: object, replacement: str, reason: str) -> None:
        if contains_code(rejected):
            reason = "rejected markup or code"
        self.append(DesignRepair(path=path, rejected=safe_repr(rejected), replacement=replacement, reason=reason))


def _slug(value: str) -> str:
    return re.sub(r"[\s_]+", "-", value.strip().lower())


def match_option(value: object, allowed: list[str], family: str, legacy: dict | None = None) -> str | None:
    """Find the allowed option an input most plausibly meant."""
    if not isinstance(value, str) or contains_code(value):
        return None
    if value in allowed:
        return value
    slug = _slug(value)
    if slug in allowed:
        return slug
    for table in (legacy or {}, SYNONYMS.get(family, {})):
        candidate = table.get(slug)
        if candidate in allowed:
            return candidate
    close = difflib.get_close_matches(slug, allowed, n=1, cutoff=0.8)
    return close[0] if close else None


def _option(value: object, allowed: list[str], family: str, fallback: str, path: str, log: RepairLog, legacy: dict | None = None) -> str:
    if value in allowed:
        return value
    matched = match_option(value, allowed, family, legacy)
    replacement = matched or fallback
    reason = "missing value" if value is None else ("normalised to the closest allowed value" if matched else "not in the component contract")
    log.add(path, value, replacement, reason)
    return replacement


def _drop_unknown(raw: dict, known: set[str], path: str, log: RepairLog) -> None:
    for key in raw:
        if key not in known:
            name = key if isinstance(key, str) and re.fullmatch(r"[A-Za-z_][\w-]{0,40}", key) else "<invalid>"
            log.add(f"{path}.{name}", raw[key], "", "unknown field removed")


def _text(value: object, fallback: str, path: str, log: RepairLog, limit: int) -> str:
    cleaned = plain_text(value, limit)
    if cleaned:
        return cleaned
    if value not in (None, ""):
        log.add(path, value, fallback, "replaced unusable text")
    return fallback


def repair_direction(raw: object, director: DesignDirectorInput, signals: DesignSignals, log: RepairLog) -> DesignDirection:
    baseline = rule_direction(director, signals)
    if not isinstance(raw, dict):
        log.add("direction", raw, baseline.archetype, "design direction was not an object")
        raw = {}
    data = dict(raw)
    for field, aliases in DIRECTION_ALIASES.items():
        for alias in aliases:
            if alias in data:
                data.setdefault(field, data.pop(alias))
    _drop_unknown(data, set(DesignDirection.model_fields), "direction", log)

    prefs = director.preferences
    requested = resolve_archetype(prefs.archetype)
    if prefs.archetype and not requested:
        log.add("preferences.archetype", prefs.archetype, baseline.archetype, "unknown archetype ignored")

    archetype = requested
    if archetype is None:
        value = data.get("archetype")
        archetype = value if isinstance(value, str) and value in ARCHETYPES else None
        if archetype is None:
            archetype = (resolve_archetype(value) if isinstance(value, str) and not contains_code(value) else None) or baseline.archetype
            if raw:
                log.add("direction.archetype", value, archetype, "unknown archetype replaced")
    if archetype != baseline.archetype:
        baseline = rule_direction(director, signals, archetype)

    values: dict[str, str] = {"archetype": archetype}
    for field in THEME_FIELDS:
        fallback = getattr(baseline, field)
        value = data.get(field, fallback) if not raw else data.get(field)
        path = f"direction.{field}"
        if field == "accent":
            if value in (None, ""):
                values[field] = fallback
            elif isinstance(value, str) and HEX_RE.match(value.strip()):
                values[field] = value.strip().lower()
            else:
                log.add(path, value, fallback, "accent must be a #RRGGBB colour")
                values[field] = fallback
        else:
            values[field] = _option(value, theme_options(field), field, fallback, path, log)

        wanted = prefs.theme.get(field)
        if wanted:
            if field == "accent":
                chosen = wanted.lower() if HEX_RE.match(wanted) else None
            else:
                chosen = match_option(wanted, theme_options(field), field)
            if chosen:
                values[field] = chosen
            else:
                log.add(f"preferences.theme.{field}", wanted, values[field], "invalid preference ignored")

    values["rationale"] = _text(data.get("rationale"), baseline.rationale, "direction.rationale", log, 600)
    return DesignDirection(**values)


def _raw_sections(raw: dict) -> list:
    sections = raw.get("sections")
    if isinstance(sections, dict):
        return [{"kind": k, **v} if isinstance(v, dict) else {"kind": k, "variant": v} for k, v in sections.items()]
    return sections if isinstance(sections, list) else []


def repair_layout(raw: object, director: DesignDirectorInput, direction: DesignDirection, signals: DesignSignals, log: RepairLog) -> LayoutComposition:
    baseline = rule_layout(director, direction, signals)
    archetype = ARCHETYPES[direction.archetype]
    base = load_contract()["sectionBase"]
    defaults = {s.kind: s for s in baseline.sections}

    if not isinstance(raw, dict):
        log.add("layout", raw, "rule-based layout", "layout was not an object")
        raw = {}
    _drop_unknown(raw, {"sections", "rationale", "layout_rationale", "section_order", "order"}, "layout", log)

    entries: dict[str, dict] = {}
    proposed_order: list[str] = []
    for index, entry in enumerate(_raw_sections(raw)):
        path = f"layout.sections[{index}]"
        if not isinstance(entry, dict):
            log.add(path, entry, "", "layout entry was not an object")
            continue
        raw_kind = entry.get("kind") or entry.get("type")
        kind = raw_kind if isinstance(raw_kind, str) and raw_kind in KIND_COMPONENTS else resolve_kind(raw_kind)
        if kind is None and isinstance(entry.get("component"), str):
            kind = next((k for k, s in defaults.items() if s.component == entry["component"] and k not in entries), None)
        if kind not in defaults:
            log.add(path, entry.get("kind") or entry.get("component"), "", "section is not available for this business")
            continue
        if kind in entries:
            log.add(path, kind, "", "duplicate section removed")
            continue
        _drop_unknown(entry, set(SectionLayout.model_fields) | {"type"}, path, log)
        entries[kind] = {**entry, "_path": path}
        proposed_order.append(kind)

    explicit = raw.get("section_order") or raw.get("order")
    if isinstance(explicit, list):
        listed = []
        for value in explicit:
            kind = value if isinstance(value, str) and value in defaults else resolve_kind(value)
            if kind in defaults and kind not in listed:
                listed.append(kind)
            elif kind not in defaults:
                log.add("layout.section_order", value, "", "unknown section removed from order")
        proposed_order = listed + [k for k in proposed_order if k not in listed]

    middle = [s.kind for s in baseline.sections if s.kind not in ("navbar", "hero", "contact", "footer")]
    order: list[str] = []
    for kind in [*director.preferences.section_order, *proposed_order, *middle]:
        if kind in middle and kind not in order:
            order.append(kind)
    kinds = ["navbar", "hero", *order, *(["contact"] if "contact" in defaults else []), "footer"]

    def build(kind: str, hero_variant: str | None) -> SectionLayout:
        default = defaults[kind]
        entry = entries.get(kind)
        if entry is None:
            if raw:
                log.add(f"layout.{kind}", None, default.variant, "missing section restored")
            entry, path = {}, f"layout.{kind}"
            source = default.model_dump()
        else:
            path = entry["_path"]
            source = entry

        options = list(allowed_components(kind, signals.sections.get(kind)))
        component = source.get("component", default.component)
        if component not in options:
            matched = next((o for o in options if isinstance(component, str) and o.lower() == component.strip().lower()), None)
            replacement = matched or default.component
            log.add(f"{path}.component", component, replacement, f"{kind} can only use {', '.join(options)}")
            component = replacement

        allowed = variant_ids(component)
        fallback = default.variant if component == default.component else choose_variant(kind, component, archetype, direction, signals, hero_variant)
        if variant_issue(kind, component, fallback, signals, hero_variant):
            fallback = choose_variant(kind, component, archetype, direction, signals, hero_variant)
        variant = _option(source.get("variant"), allowed, "variant", fallback, f"{path}.variant", log, get_component(component)["legacyVariants"])

        wanted = director.preferences.variants.get(kind)
        if wanted:
            chosen = match_option(wanted, allowed, "variant", get_component(component)["legacyVariants"])
            if chosen:
                variant = chosen
            else:
                log.add(f"preferences.variants.{kind}", wanted, variant, "invalid preference ignored")

        issue = variant_issue(kind, component, variant, signals, hero_variant)
        if issue:
            log.add(f"{path}.variant", variant, fallback, issue)
            variant = fallback

        tone = _option(source.get("tone"), base["tone"], "tone", default.tone, f"{path}.tone", log)
        spacing = _option(source.get("spacing"), base["spacing"], "spacing", default.spacing, f"{path}.spacing", log)

        columns = columns_for(kind, component, variant, direction, signals)
        requested_columns = source.get("columns")
        if component == "ProductGrid" and requested_columns is not None:
            column_options = get_component("ProductGrid")["properties"]["columns"]["options"]
            candidate = str(requested_columns)
            if candidate in column_options:
                columns = candidate
            else:
                log.add(f"{path}.columns", requested_columns, columns, "invalid column count")

        reason = default.rationale if (component, variant) == (default.component, default.variant) else f"{component} {variant} chosen for {kind}."
        if source.get("variant") != variant and source.get("rationale") and not contains_code(source.get("rationale")):
            source = {**source, "rationale": reason}
        return SectionLayout(
            kind=kind,
            component=component,
            variant=variant,
            tone=tone,
            spacing=spacing,
            columns=columns,
            rationale=_text(source.get("rationale"), reason, f"{path}.rationale", log, 300),
        )

    hero = build("hero", None)
    built = {"hero": hero}
    for kind in kinds:
        if kind != "hero":
            built[kind] = build(kind, hero.variant)

    sections = [built[k] for k in kinds]
    _balance_tones(sections, log)
    rationale = _text(raw.get("rationale") or raw.get("layout_rationale"), baseline.rationale, "layout.rationale", log, 600)
    return LayoutComposition(sections=sections, rationale=rationale)


def _balance_tones(sections: list[SectionLayout], log: RepairLog) -> None:
    """Keep the page visually consistent: at most one accent section and no repeated inverse runs."""
    seen_accent = False
    previous = None
    for index, section in enumerate(sections):
        replacement = None
        if section.tone == "accent":
            if seen_accent:
                replacement = "muted"
            seen_accent = True
        elif section.tone == "inverse" and previous == "inverse" and section.kind != "footer":
            replacement = "base"
        if replacement:
            log.add(f"layout.{section.kind}.tone", section.tone, replacement, "rebalanced section tones")
            sections[index] = section.model_copy(update={"tone": replacement})
        previous = sections[index].tone
