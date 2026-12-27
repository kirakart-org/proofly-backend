"""Converts validated LangGraph website content into Puck StudioData."""

import copy
from dataclasses import dataclass, field

from pydantic import ValidationError

from ai.design_engine.aliases import KIND_ALTERNATIVES, KIND_COMPONENTS, KIND_LABELS, normalize_type, resolve_kind
from ai.design_engine.business import Business
from ai.design_engine.contract import load_contract, variant_ids
from ai.design_engine.design import DesignChoice, resolve_design
from ai.design_engine.issues import Issue, IssueLog
from ai.design_engine.mappers import ALTERNATE_MAPPERS, MAPPERS, MappedSection, MappingContext, new_props
from ai.design_engine.sanitize import external_url, href_kind, image_url, link, mailto_href, social_url, tel_href, text
from ai.design_engine.validator import validate_studio_data
from ai.website_builder.schemas.website_content import WebsiteContent

MAX_NAV_LINKS = 5


class ConversionError(ValueError):
    def __init__(self, errors: list[Issue]):
        self.errors = errors
        super().__init__("; ".join(str(e) for e in errors))


@dataclass
class ConversionResult:
    data: dict | None
    preset: str = ""
    errors: list[Issue] = field(default_factory=list)
    warnings: list[Issue] = field(default_factory=list)
    unmapped_links: list[dict] = field(default_factory=list)

    @property
    def is_valid(self) -> bool:
        return self.data is not None and not self.errors

    def unwrap(self) -> dict:
        if not self.is_valid:
            raise ConversionError(self.errors)
        return self.data


def _collect_sections(content: dict, plan: dict | None, log: IssueLog) -> list[tuple[str, dict, str]]:
    collected: dict[str, tuple[dict, str, int]] = {}
    hidden: set[str] = set()
    for index, section in enumerate(content.get("sections") or []):
        path = f"generated_content.sections[{index}]"
        if not isinstance(section, dict):
            log.error("invalid_section", path, "Section must be an object.")
            continue
        kind = resolve_kind(section.get("type"))
        if kind is None:
            log.error(
                "unknown_section_type",
                f"{path}.type",
                f"Unknown section type {section.get('type')!r}. Supported kinds: {', '.join(KIND_COMPONENTS)}.",
            )
            continue
        if section.get("visible") is False:
            hidden.add(kind)
            log.warn("hidden_section", path, f"Skipped hidden {kind} section.")
            continue
        if kind in collected:
            first = collected[kind][0]
            extra = section.get("items") if isinstance(section.get("items"), list) else []
            first["items"] = list(first.get("items") or []) + list(extra)
            log.warn("duplicate_section", path, f"Merged duplicate {kind} section into {collected[kind][1]}.")
            continue
        collected[kind] = (copy.deepcopy(section), path, index)

    priorities: dict[str, int] = {}
    planned = plan.get("sections") if isinstance(plan, dict) else None
    for entry in planned if isinstance(planned, list) else []:
        if isinstance(entry, dict):
            kind = resolve_kind(entry.get("type"))
            priority = entry.get("priority")
            if kind and isinstance(priority, int) and kind not in priorities:
                priorities[kind] = priority
            # A planned contact section can be rebuilt entirely from trusted records.
            if kind == "contact" and entry.get("required", True) and "contact" not in collected and "contact" not in hidden:
                collected["contact"] = ({"type": "contact"}, "website_plan.sections[contact]", len(collected))
                log.warn("planned_section_restored", "website_plan.sections[contact]", "Added the planned contact section from business records.")

    def order(item):
        kind, (_, _, index) = item
        if kind == "hero":
            return (0, 0, index)
        if kind == "contact":
            return (2, 0, index)
        return (1, priorities.get(kind, 10_000), index)

    return [(kind, section, path) for kind, (section, path, _) in sorted(collected.items(), key=order)]


def _resolve_cta(cta: object, business: Business, present: dict[str, str], current: str, path: str, log: IssueLog) -> dict:
    if not isinstance(cta, dict):
        return link()
    label = text(cta.get("label"))
    if not label:
        return link()

    url = text(cta.get("url"))
    if url:
        if url.startswith("#"):
            kind = resolve_kind(url[1:])
            target = present.get(kind) if kind else None
            if target and target != current:
                return link(label, f"#{target}")
            log.warn("unresolved_cta", path, f"Dropped CTA {label!r}: section {url!r} is not on the page.")
            return link()
        normalized = url if href_kind(url) in ("mailto", "tel") else external_url(url)
        if normalized and normalized in business.trusted_links:
            return link(label, normalized)
        log.warn("untrusted_cta", path, f"CTA target {url!r} is not a business link; using an internal target.")

    action = normalize_type(cta.get("action"))
    stripped = action
    for prefix in ("scroll_to_", "go_to_", "view_", "open_", "navigate_to_"):
        if stripped.startswith(prefix):
            stripped = stripped[len(prefix):]
            break

    if action in ("email", "mail", "mailto"):
        href = mailto_href(business.email)
        if href:
            return link(label, href)
    if action in ("call", "phone", "tel"):
        href = tel_href(business.phone)
        if href:
            return link(label, href)

    candidates = [resolve_kind(stripped)]
    if action in ("contact", "contact_us", "enquire", "inquire", "book", "booking", "book_now", "get_quote", "quote", "enquiry", "inquiry", "get_started", "email", "mail", "mailto", "call", "phone", "tel"):
        candidates = ["contact"]
    elif action in ("shop", "buy", "order", "shop_now", "order_now", "browse"):
        candidates = ["products", "services", "contact"]
    elif action in ("scroll", "explore", "learn_more", "view", "discover", ""):
        candidates = [k for k in present if k != "hero"]
    elif candidates[0] is None:
        candidates = [resolve_kind(part) for part in stripped.split("_") if resolve_kind(part)]

    for kind in candidates:
        target = present.get(kind) if kind else None
        if target and target != current:
            return link(label, f"#{target}")

    log.warn("unresolved_cta", path, f"Dropped CTA {label!r}: no matching target for action {cta.get('action')!r}.")
    return link()


def _choose_variant(section: MappedSection, choice: DesignChoice, log: IssueLog) -> str:
    kind, props = section.kind, section.props
    variant = choice.variants[kind]
    fallback, reason = None, ""

    if kind == "hero" and not props["image"] and variant != "centered":
        fallback, reason = "centered", "the hero has no image"
    elif kind == "contact" and not props["image"] and variant != "centered":
        fallback, reason = "centered", "the contact section has no image"
    elif kind == "about" and variant == "centered" and not props["secondaryImage"]:
        fallback, reason = "split", "there is no secondary image"
    elif kind in ("products", "services") and variant != "menu" and not any(p["image"] for p in props["products"]):
        fallback, reason = "menu", f"none of the {kind} have images"
    elif kind in ("products", "services") and variant == "three-column" and len(props["products"]) < 3:
        fallback, reason = "two-column", "there are fewer than three items"
    elif kind == "testimonials" and variant == "carousel" and len(props["testimonials"]) < 3:
        fallback, reason = "cards", "there are fewer than three testimonials"

    if fallback is None:
        return variant
    if kind in choice.overridden:
        log.warn("variant_data_mismatch", section.path, f"Kept requested {variant!r} variant although {reason}.")
        return variant
    log.warn("variant_adjusted", section.path, f"Used {fallback!r} instead of {variant!r} because {reason}.")
    return fallback


def _apply_design(section: MappedSection, choice: DesignChoice, log: IssueLog) -> None:
    props = section.props
    planned = choice.layout.get(section.kind)
    if planned is not None:
        props["variant"] = planned["variant"]
        props["tone"] = planned["tone"]
        props["spacing"] = planned["spacing"]
        if section.kind == "contact" and props["variant"] == "centered":
            props["image"] = ""
        if "columns" in props:
            count = len(props["products"])
            props["columns"] = planned.get("columns") or ("2" if count < 3 else "3")
        return
    props["variant"] = _choose_variant(section, choice, log)
    props["tone"] = choice.preset.tones.get(section.kind, "base")
    props["spacing"] = choice.preset.spacing if section.kind not in ("navbar", "footer") else "regular"
    if section.kind == "contact" and props["variant"] == "centered":
        props["image"] = ""
    if section.kind in ("products", "services"):
        props["columns"] = "2" if len(props["products"]) < 3 else "3"


def _navbar(business: Business, sections: list[MappedSection], source: dict | None, choice: DesignChoice, log: IssueLog) -> MappedSection:
    props = new_props("navbar")
    nav_targets = [s for s in sections if s.kind != "hero"] or sections
    props["brand"] = business.name
    props["links"] = [link(KIND_LABELS[s.kind], f"#{s.props['anchor']}") for s in nav_targets[:MAX_NAV_LINKS]]
    props["sticky"] = True
    contact = next((s for s in sections if s.kind == "contact"), None)
    if contact:
        props["cta"] = link("Contact us", f"#{contact.props['anchor']}")
    navbar = MappedSection("navbar", props, source or {}, "navbar")
    _apply_design(navbar, choice, log)

    hero = next((s for s in sections if s.kind == "hero"), None)
    if props["variant"] == "transparent" and not (hero and hero.props["variant"] == "fullscreen"):
        if "navbar" in choice.overridden:
            log.warn("variant_data_mismatch", "navbar", "Transparent navbar is intended for use above a fullscreen hero.")
        else:
            log.warn("variant_adjusted", "navbar", "Used 'classic' instead of 'transparent' because the hero is not fullscreen.")
            props["variant"] = "classic"
    if props["variant"] == "announcement":
        announcement = text((source or {}).get("headline")) or business.category
        if announcement:
            props["announcement"] = announcement
        elif "navbar" in choice.overridden:
            log.warn("variant_data_mismatch", "navbar", "Announcement navbar has no announcement text.")
        else:
            log.warn("variant_adjusted", "navbar", "Used 'classic' instead of 'announcement' because there is no announcement text.")
            props["variant"] = "classic"
    return navbar


def _footer(business: Business, content: dict, sections: list[MappedSection], source: dict | None, choice: DesignChoice, log: IssueLog) -> MappedSection:
    props = new_props("footer")
    props["brand"] = business.name
    props["tagline"] = text((source or {}).get("description")) or text(content.get("tagline")) or business.description
    props["linksTitle"] = "Navigate"
    props["links"] = [link(KIND_LABELS[s.kind], f"#{s.props['anchor']}") for s in sections]
    props["socials"] = copy.deepcopy(business.socials)
    props["copyright"] = f"© {business.name}"
    props["showNewsletter"] = False
    footer = MappedSection("footer", props, source or {}, "footer")
    _apply_design(footer, choice, log)
    if "footer" not in choice.layout:
        props["spacing"] = "compact"
    return footer


def _resolve_layout(layout: object, choice: DesignChoice, log: IssueLog) -> list[str]:
    """Validate a composed layout and return its section order."""
    if not isinstance(layout, list):
        log.error("invalid_layout", "layout", "Layout must be a list of section layouts.")
        return []
    base = load_contract()["sectionBase"]
    columns = load_contract()["components"]["ProductGrid"]["properties"]["columns"]["options"]
    order: list[str] = []
    for index, entry in enumerate(layout):
        path = f"layout[{index}]"
        if not isinstance(entry, dict) or entry.get("kind") not in KIND_COMPONENTS:
            log.error("invalid_layout", path, "Layout entry needs a known section kind.")
            continue
        kind = entry["kind"]
        if kind in order:
            log.error("invalid_layout", path, f"Duplicate layout entry for {kind}.")
            continue
        order.append(kind)
        component = entry.get("component") or KIND_COMPONENTS[kind]
        if component not in KIND_ALTERNATIVES[kind]:
            log.error("invalid_component", f"{path}.component", f"{component!r} cannot render {kind}. Allowed: {', '.join(KIND_ALTERNATIVES[kind])}.")
            continue
        variant = entry.get("variant")
        if variant not in variant_ids(component):
            log.error("invalid_variant", f"{path}.variant", f"{variant!r} is not a {component} variant. Allowed: {', '.join(variant_ids(component))}.")
            continue
        if entry.get("tone") not in base["tone"] or entry.get("spacing") not in base["spacing"]:
            log.error("invalid_theme_token", path, f"Invalid tone or spacing for {kind}.")
            continue
        planned = {"component": component, "variant": variant, "tone": entry["tone"], "spacing": entry["spacing"]}
        if entry.get("columns") is not None:
            if entry["columns"] not in columns:
                log.error("invalid_option", f"{path}.columns", f"{entry['columns']!r} is not a valid column count.")
                continue
            planned["columns"] = entry["columns"]
        choice.layout[kind] = planned
        choice.overridden.add(kind)
    return order


def _check_business_links(business: Business, log: IssueLog) -> None:
    brand = business.raw.get("brand") if isinstance(business.raw.get("brand"), dict) else {}
    cover = text(brand.get("cover_url"))
    if cover and not image_url(cover):
        log.warn("invalid_image_url", "business_context.brand.cover_url", f"Ignored unsupported image URL {cover!r}.")
    socials = business.raw.get("social_links") if isinstance(business.raw.get("social_links"), dict) else {}
    for platform, value in socials.items():
        if text(value) and not social_url(str(platform), value):
            log.warn("invalid_link", f"business_context.social_links.{platform}", f"Ignored unsupported social link {value!r}.")


def convert_to_studio_data(
    generated_content: dict,
    business_context: dict,
    *,
    design: dict | None = None,
    website_plan: dict | None = None,
    business_analysis: dict | None = None,
    layout: list[dict] | None = None,
) -> ConversionResult:
    """Convert validated website content into StudioData.

    `design` may contain `preset`, `theme` overrides and `variants` keyed by
    component name or section kind. Invalid overrides are reported as errors.
    `layout` is an ordered list of {kind, component, variant, tone, spacing}.
    """
    log = IssueLog()
    business = Business.from_context(business_context)

    if not isinstance(generated_content, dict):
        log.error("invalid_content", "generated_content", "Generated content must be an object.")
        return ConversionResult(None, errors=log.errors)
    if not business.name:
        log.error("missing_business_data", "business_context.business_name", "Business name is required.")
        return ConversionResult(None, errors=log.errors)

    try:
        WebsiteContent.model_validate(generated_content)
    except ValidationError as exc:
        for err in exc.errors():
            loc = ".".join(str(p) for p in err["loc"])
            log.error("invalid_content", f"generated_content.{loc}", err["msg"])
        return ConversionResult(None, errors=log.errors)

    if text(generated_content.get("business_name")) != business.name:
        log.error("business_mismatch", "generated_content.business_name", "Business name does not match the business context.")
        return ConversionResult(None, errors=log.errors)
    if generated_content.get("website_type", "single_page") != "single_page":
        log.error("unsupported_website_type", "generated_content.website_type", "Only single_page websites can be converted.")
        return ConversionResult(None, errors=log.errors)

    _check_business_links(business, log)
    choice = resolve_design(business.raw, design, business_analysis, log)
    layout_order = _resolve_layout(layout, choice, log) if layout is not None else []
    ctx = MappingContext(business, log)

    collected = _collect_sections(generated_content, website_plan, log)
    chrome = {kind: section for kind, section, _ in collected if kind in ("navbar", "footer")}
    body = [entry for entry in collected if entry[0] in MAPPERS]
    if not any(kind == "hero" for kind, _, _ in body):
        log.warn("missing_hero", "generated_content.sections", "No hero section was provided; using the business name and description.")
        body.insert(0, ("hero", {"type": "hero"}, "generated_content.sections[hero]"))

    sections: list[MappedSection] = []
    for kind, source, path in body:
        component = choice.layout.get(kind, {}).get("component", KIND_COMPONENTS[kind])
        alternate = ALTERNATE_MAPPERS.get((kind, component))
        if alternate:
            props = alternate(source, ctx, path)
            if props is not None:
                sections.append(MappedSection(kind, props, source, path, component))
                continue
            # Fall back to the default component for this kind.
            choice.layout.pop(kind)
            choice.overridden.discard(kind)
        props = MAPPERS[kind](source, ctx, path)
        if props is not None:
            sections.append(MappedSection(kind, props, source, path))

    if layout_order:
        rank = {kind: i for i, kind in enumerate(layout_order)}
        sections.sort(key=lambda s: (0 if s.kind == "hero" else 2 if s.kind == "contact" else 1, rank.get(s.kind, len(rank))))

    present = {s.kind: s.props["anchor"] for s in sections}
    for section in sections:
        props, source, path = section.props, section.source, section.path
        current = props["anchor"]
        if "primaryCta" in props:
            props["primaryCta"] = _resolve_cta(source.get("primary_cta"), business, present, current, f"{path}.primary_cta", log)
            props["secondaryCta"] = _resolve_cta(source.get("secondary_cta"), business, present, current, f"{path}.secondary_cta", log)
            if props["secondaryCta"]["href"] and props["secondaryCta"]["href"] == props["primaryCta"]["href"]:
                props["secondaryCta"] = link()
        elif "cta" in props:
            props["cta"] = _resolve_cta(source.get("primary_cta"), business, present, current, f"{path}.primary_cta", log)
        _apply_design(section, choice, log)

    ordered = [
        _navbar(business, sections, chrome.get("navbar"), choice, log),
        *sections,
        _footer(business, generated_content, sections, chrome.get("footer"), choice, log),
    ]

    contract = load_contract()
    content = []
    for section in ordered:
        section.props["id"] = f"{section.component}-{section.kind}"
        keys = [k for k in contract["components"][section.component]["properties"] if k != "id"] + ["id"]
        content.append({"type": section.component, "props": {k: section.props[k] for k in keys}})

    root_values = {
        **choice.theme,
        "title": text(generated_content.get("seo_title")) or business.name,
        "description": text(generated_content.get("seo_description")) or business.description,
    }
    data = {
        "root": {"props": {k: root_values[k] for k in contract["root"]["properties"]}},
        "content": content,
        "zones": {},
    }

    report = validate_studio_data(data, business.raw)
    return ConversionResult(
        data=data,
        preset=choice.preset.name,
        errors=log.errors + report.errors,
        warnings=log.warnings + report.warnings,
        unmapped_links=ctx.unmapped_links,
    )


def inspect_sections(generated_content: dict, business_context: dict, website_plan: dict | None = None) -> list[MappedSection]:
    """Return the body sections the converter would build, before design is applied."""
    log = IssueLog()
    ctx = MappingContext(Business.from_context(business_context), log)
    collected = _collect_sections(generated_content, website_plan, log)
    body = [entry for entry in collected if entry[0] in MAPPERS]
    if not any(kind == "hero" for kind, _, _ in body):
        body.insert(0, ("hero", {"type": "hero"}, "generated_content.sections[hero]"))
    sections = []
    for kind, source, path in body:
        props = MAPPERS[kind](source, ctx, path)
        if props is not None:
            sections.append(MappedSection(kind, props, source, path))
    for kind, source, path in collected:
        if kind in ("navbar", "footer"):
            sections.append(MappedSection(kind, new_props(kind), source, path))
    return sections


def convert_generation_state(state: dict, *, design: dict | None = None, layout: list[dict] | None = None) -> ConversionResult:
    """Convert the output of the existing website builder graph."""
    if not isinstance(state, dict):
        return ConversionResult(None, errors=[Issue("invalid_content", "state", "Generation state must be an object.")])
    status = state.get("generation_status")
    if status is not None and status not in ("content_validated", "completed"):
        return ConversionResult(None, errors=[Issue("unvalidated_content", "state.generation_status", f"Expected validated content, got {status!r}.")])
    if state.get("validation_errors"):
        return ConversionResult(None, errors=[Issue("unvalidated_content", "state.validation_errors", "Generation state has validation errors.")])
    return convert_to_studio_data(
        state.get("generated_content"),
        state.get("business_context"),
        design=design,
        website_plan=state.get("website_plan"),
        business_analysis=state.get("business_analysis"),
        layout=layout,
    )


__all__ = ["ConversionError", "ConversionResult", "convert_generation_state", "convert_to_studio_data"]
