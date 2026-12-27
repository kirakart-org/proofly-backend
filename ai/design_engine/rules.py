"""Deterministic design intelligence used in mock mode and as the repair baseline."""

from ai.design_engine.aliases import KIND_ALTERNATIVES, KIND_LABELS
from ai.design_engine.archetypes import ARCHETYPES, DEFAULT_ARCHETYPE, Archetype
from ai.design_engine.contract import load_contract, variant_ids
from ai.design_engine.design import brand_accent
from ai.design_engine.safety import plain_text
from ai.design_engine.schemas import DesignDirection, DesignDirectorInput, LayoutComposition, SectionLayout, theme_options
from ai.design_engine.signals import DesignSignals, SectionInventory

INDUSTRY_ARCHETYPE = {
    "bakery": "artisan_warm",
    "restaurant": "culinary_classic",
    "photography": "cinematic_luxury",
    "agency": "bold_studio",
    "freelancer": "independent_craft",
    "wellness": "calm_wellness",
    "retail": "modern_commerce",
    "professional": "refined_professional",
}

TRAIT_ARCHETYPE = {
    "luxury": "cinematic_luxury",
    "bold": "bold_studio",
    "warm": "artisan_warm",
    "minimal": "independent_craft",
    "professional": "refined_professional",
    "creative": "independent_craft",
    "modern": "modern_commerce",
    "classic": "culinary_classic",
    "dark": "cinematic_luxury",
}

PRESET_ARCHETYPE = {
    "bakery": "artisan_warm",
    "photographer": "cinematic_luxury",
    "agency": "bold_studio",
    "default": DEFAULT_ARCHETYPE,
}

TRAIT_TOKENS = {
    "luxury": {"palette": "noir", "typography": "cinematic", "corners": "sharp", "density": "airy", "image_treatment": "cinematic"},
    "bold": {"palette": "volt", "typography": "bold", "corners": "round", "image_treatment": "vivid"},
    "minimal": {"typography": "modern", "density": "airy", "image_treatment": "natural", "layout_width": "narrow"},
    "warm": {"palette": "hearth", "typography": "editorial", "corners": "soft", "image_treatment": "warm"},
    "professional": {"palette": "coastal", "typography": "modern", "corners": "sharp"},
    "creative": {"typography": "editorial", "corners": "round", "image_treatment": "vivid"},
    "modern": {"typography": "modern", "corners": "soft"},
    "classic": {"typography": "classic", "corners": "sharp"},
    "dark": {"palette": "noir", "image_treatment": "cinematic"},
}

BRAND_PALETTES = {"forest": "sage", "ocean": "coastal", "rose": "blush", "amber": "hearth"}

OBJECTIVE_LEAD = {
    "sell": ("products", "services"),
    "showcase": ("portfolio", "services", "products"),
    "leads": ("services", "portfolio", "products"),
    "trust": ("testimonials", "about"),
    "awareness": ("about", "portfolio"),
}

TRAIT_VARIANTS = {
    "luxury": {"Navbar": "minimal", "Hero": "fullscreen", "ImageGallery": "masonry", "Testimonials": "spotlight"},
    "bold": {"Navbar": "announcement", "Hero": "centered", "ProductGrid": "featured", "Footer": "wordmark"},
    "minimal": {"Navbar": "minimal", "Hero": "split", "Testimonials": "minimal", "Footer": "centered"},
    "warm": {"Navbar": "centered", "Hero": "asymmetric", "ImageGallery": "collage", "Testimonials": "quote"},
    "professional": {"Navbar": "classic", "Hero": "split", "ProductGrid": "three-column", "Footer": "columns"},
    "creative": {"Navbar": "floating", "Hero": "asymmetric", "ProductGrid": "masonry", "ImageGallery": "masonry"},
    "modern": {"Navbar": "floating", "Hero": "centered", "ImageGallery": "grid"},
    "classic": {"Navbar": "centered", "Hero": "editorial", "Testimonials": "quote"},
}

DENSITY_SPACING = {"compact": "compact", "regular": "regular", "airy": "spacious"}


def _pick(scores: dict[str, float], signals: DesignSignals, key: str, jitter: float = 0.6, band: float | None = None) -> str:
    """Choose the best option, varying deterministically among close contenders."""
    top = max(scores.values())
    contenders = {o: s for o, s in scores.items() if band is None or s >= top - band}
    return max(contenders, key=lambda option: (contenders[option] + jitter * signals.jitter(key, option), option))


def _ranked(options: tuple[str, ...], allowed: list[str], weight: float = 3.0) -> dict[str, float]:
    return {option: weight - i * 0.9 for i, option in enumerate(options) if option in allowed}


def resolve_archetype(value: str | None) -> str | None:
    if not value:
        return None
    key = value.strip().lower().replace(" ", "_").replace("-", "_")
    if key in ARCHETYPES:
        return key
    return PRESET_ARCHETYPE.get(key) or INDUSTRY_ARCHETYPE.get(key) or TRAIT_ARCHETYPE.get(key)


def choose_archetype(director: DesignDirectorInput, signals: DesignSignals) -> str:
    requested = resolve_archetype(director.preferences.archetype)
    if requested:
        return requested
    scores = {name: 0.0 for name in ARCHETYPES}
    scores[DEFAULT_ARCHETYPE] += 0.5
    if signals.industry in INDUSTRY_ARCHETYPE:
        scores[INDUSTRY_ARCHETYPE[signals.industry]] += 6
    for trait in signals.traits:
        scores[TRAIT_ARCHETYPE[trait]] += 1.2
    for trait in signals.preferred_traits:
        scores[TRAIT_ARCHETYPE[trait]] += 4
    if signals.product_count >= 8:
        scores["modern_commerce"] += 1
    if signals.portfolio_images >= 6:
        scores["cinematic_luxury"] += 0.8
    return _pick(scores, signals, "archetype", jitter=0.3)


def _token_scores(field: str, archetype: Archetype, director: DesignDirectorInput, signals: DesignSignals) -> dict[str, float]:
    allowed = theme_options(field)
    scores = _ranked(archetype.theme[field], allowed)

    def bump(option: str | None, amount: float, admit: bool = False) -> None:
        if option not in allowed:
            return
        if option in scores:
            scores[option] += amount
        elif admit:
            scores[option] = amount

    for trait in signals.traits:
        bump(TRAIT_TOKENS.get(trait, {}).get(field), 0.8)
    for trait in signals.preferred_traits:
        bump(TRAIT_TOKENS.get(trait, {}).get(field), 3.5, admit=True)

    if field == "palette":
        for token in director.existing_theme.lower().split():
            bump(BRAND_PALETTES.get(token), 1.0)
    elif field == "layout_width":
        if signals.portfolio_images >= 6 or signals.product_count >= 9:
            bump("wide", 1.5, admit=True)
        elif signals.image_count <= 1:
            bump("narrow", 1.0)
    elif field == "density":
        if signals.product_count + signals.service_count >= 10:
            bump("compact", 1.2)
        elif signals.objective == "showcase":
            bump("airy", 0.8)
    elif field == "image_treatment" and signals.image_count == 0:
        bump("natural", 2.0, admit=True)
    return scores or {allowed[0]: 0.0}


_GOALS = {
    "sell": "selling your products",
    "showcase": "showcasing your work",
    "leads": "bringing in new enquiries",
    "trust": "building trust",
    "awareness": "introducing your brand",
}


def _goal(signals: DesignSignals) -> str:
    return _GOALS.get(signals.objective, "growing your business")


def rule_direction(director: DesignDirectorInput, signals: DesignSignals, archetype_name: str | None = None) -> DesignDirection:
    archetype = ARCHETYPES[archetype_name or choose_archetype(director, signals)]
    tokens = {
        field: _pick(_token_scores(field, archetype, director, signals), signals, field,
                     jitter=0.6 if field in ("palette", "typography") else 1.0, band=1.0)
        for field in archetype.theme
    }
    audience = ", ".join(director.target_audience[:2]) or "its customers"
    subject = director.business_category or signals.industry
    shown = {f: director.preferences.theme.get(f) if director.preferences.theme.get(f) in theme_options(f) else v for f, v in tokens.items()}
    rationale = (
        f"{archetype.label} direction for {subject}, aimed at {audience}. "
        f"{shown['palette'].title()} palette with {shown['typography']} type and {shown['density']} spacing "
        f"supports the goal of {_goal(signals)}."
    )
    if director.preferences.style:
        rationale += f" Adjusted for the requested {director.preferences.style} style."
    return DesignDirection(
        archetype=archetype.name,
        accent=brand_accent(director.existing_theme),
        rationale=plain_text(rationale, 600) or f"{archetype.label} design direction.",
        **tokens,
    )


def allowed_components(kind: str, item: SectionInventory | None) -> tuple[str, ...]:
    options = KIND_ALTERNATIVES[kind]
    if item is None:
        return options[:1]
    if kind == "services" and not (item.has_body and item.count <= 6):
        return options[:1]
    if kind == "portfolio" and item.described == 0:
        return options[:1]
    return options


def choose_component(kind: str, archetype: Archetype, signals: DesignSignals) -> str:
    item = signals.sections.get(kind)
    options = allowed_components(kind, item)
    preferred = archetype.components.get(kind)
    if preferred in options and item is not None:
        if kind == "services" and item.images == item.count and item.priced == item.count:
            return options[0]
        if kind == "portfolio" and item.described < max(1, item.count // 2):
            return options[0]
        return preferred
    return options[0]


def variant_issue(kind: str, component: str, variant: str, signals: DesignSignals, hero_variant: str | None = None) -> str | None:
    """Explain why a registered variant does not suit the available data."""
    item = signals.sections.get(kind)
    if kind == "navbar":
        if variant == "transparent" and hero_variant is not None and hero_variant != "fullscreen":
            return "a transparent navbar needs a fullscreen hero"
        if variant == "announcement" and not signals.has_announcement:
            return "there is no announcement text"
        return None
    if item is None:
        return None
    if component == "Hero" and not item.has_image and variant != "centered":
        return "the hero has no image"
    if component == "ContactSection" and not item.has_image and variant != "centered":
        return "the contact section has no image"
    if component == "BrandStory" and variant == "centered":
        secondary = item.has_secondary_image if kind == "about" else item.images >= 2
        if not secondary:
            return "there is no secondary image"
    if component == "ProductGrid":
        if item.images == 0 and variant != "menu":
            return f"none of the {kind} have images"
        if variant == "three-column" and item.count < 3:
            return "there are fewer than three items"
        if variant == "masonry" and item.count < 4:
            return "masonry needs at least four items"
        if variant == "featured" and item.count < 3:
            return "a featured layout needs at least three items"
        if variant == "horizontal" and item.count > 6:
            return "horizontal cards are too long for this many items"
    if component == "ImageGallery":
        if variant in ("masonry", "mosaic") and item.count < 3:
            return f"{variant} needs at least three images"
        if variant == "collage" and not 2 <= item.count <= 8:
            return "collage works best with two to eight images"
        if variant == "filmstrip" and item.count < 3:
            return "a filmstrip needs at least three images"
    if component == "Testimonials":
        if variant == "carousel" and item.count < 3:
            return "there are fewer than three testimonials"
        if variant == "cards" and item.count < 2:
            return "cards need at least two testimonials"
    return None


def _variant_scores(kind: str, component: str, archetype: Archetype, direction: DesignDirection, signals: DesignSignals) -> dict[str, float]:
    allowed = variant_ids(component)
    scores = _ranked(archetype.variants.get(component, ()), allowed)
    for option in allowed:
        scores.setdefault(option, 0.0)
    item = signals.sections.get(kind)

    def bump(option: str | None, amount: float) -> None:
        if option in scores:
            scores[option] += amount

    for trait in signals.traits:
        bump(TRAIT_VARIANTS.get(trait, {}).get(component), 0.6)
    for trait in signals.preferred_traits:
        bump(TRAIT_VARIANTS.get(trait, {}).get(component), 2.5)

    if component == "Navbar":
        links = len([k for k in signals.sections if k != "hero"])
        if links <= 1:
            bump("classic", 1.5)
            bump("centered", -2)
        if direction.corners == "round":
            bump("floating", 0.8)
        if signals.objective == "sell":
            bump("announcement", 0.8)
    elif component == "Hero" and item:
        if signals.objective == "showcase" and signals.has_cover:
            bump("fullscreen", 1.2)
        if signals.objective == "leads":
            bump("split", 0.6)
        if item.headline_length > 60:
            bump("asymmetric", -2)
            bump("centered", -0.8)
            bump("split", 1.0)
        if signals.image_count == 1:
            bump("split", 0.5)
    elif component == "ProductGrid" and item:
        n = item.count
        if n <= 2:
            bump("two-column", 1.5)
            bump("horizontal", 1.0)
        elif n <= 4:
            bump("featured", 0.6)
            bump("horizontal", 0.6)
        elif n <= 8:
            bump("three-column", 1.0)
            bump("masonry", 0.6)
        else:
            bump("cards", 2.5)
            bump("menu", 1.5)
        if item.images and item.images < n / 2:
            bump("menu", 2.5)
        if kind == "portfolio":
            bump("two-column", 1.5)
            bump("horizontal", 1.2)
            bump("menu", -3)
        if kind == "services" and item.described == n:
            bump("horizontal", 0.5)
    elif component == "ImageGallery" and item:
        n = item.count
        if n <= 2:
            bump("grid", 2)
        elif n >= 9:
            bump("masonry", 1.5)
            bump("mosaic", 1.0)
        if signals.objective == "showcase":
            bump("masonry", 0.8)
        elif signals.objective == "sell":
            bump("filmstrip", 0.8)
    elif component == "Testimonials" and item:
        n = item.count
        if n == 1:
            bump("spotlight", 2)
            bump("quote", 1.5)
        elif n >= 5:
            bump("carousel", 2)
        if signals.objective == "trust":
            bump("cards", 0.8)
    elif component == "ContactSection" and item:
        if signals.objective == "leads":
            bump("split", 1.0)
        if item.count >= 3:
            bump("cards", 0.8)
        elif item.count == 1:
            bump("centered", 1.5)
    elif component == "BrandStory" and item:
        if kind == "services":
            bump("split", 0.5)
        if direction.layout_width == "narrow":
            bump("centered", 0.4)
    elif component == "Footer":
        if len(signals.sections) <= 2:
            bump("centered", 1.5)
    return scores


def choose_variant(kind: str, component: str, archetype: Archetype, direction: DesignDirection, signals: DesignSignals, hero_variant: str | None = None) -> str:
    scores = _variant_scores(kind, component, archetype, direction, signals)
    usable = {v: s for v, s in scores.items() if variant_issue(kind, component, v, signals, hero_variant) is None}
    if not usable:
        usable = scores
    return _pick(usable, signals, f"{kind}.{component}", jitter=1.6, band=1.5)


def section_order(archetype: Archetype, director: DesignDirectorInput, signals: DesignSignals) -> list[str]:
    middle = [k for k in signals.content_order if k not in ("hero", "contact")]
    preferred = [k for k in director.preferences.section_order if k in middle]
    lead = next((k for k in OBJECTIVE_LEAD[signals.objective] if k in middle), None)
    order: list[str] = list(preferred)
    for kind in ((lead,) if lead else ()) + archetype.order + tuple(middle):
        if kind in middle and kind not in order:
            order.append(kind)
    if signals.objective == "leads" and "testimonials" in order and "testimonials" not in preferred:
        order.remove("testimonials")
        order.insert(min(len(order), max(2, len(preferred))), "testimonials")
    return order


def tone_plan(order: list[str], archetype: Archetype) -> dict[str, str]:
    base = load_contract()["sectionBase"]["tone"]
    tones = {"navbar": "base", "hero": "base"}
    emphasis = archetype.emphasis if archetype.emphasis in order else (order[-1] if order else None)
    previous = "base"
    for kind in order:
        if kind == emphasis:
            tone = archetype.emphasis_tone
            if tone == previous:
                tone = "inverse" if previous != "inverse" else "muted"
        else:
            tone = "muted" if previous == "base" else "base"
        tones[kind] = tone
        previous = tone
    tones["contact"] = "muted" if previous == "base" else "base"
    footer = archetype.footer_tone
    tones["footer"] = footer if footer != tones["contact"] else "inverse"
    return {k: v if v in base else base[0] for k, v in tones.items()}


def spacing_for(kind: str, direction: DesignDirection, archetype: Archetype) -> str:
    if kind == "navbar":
        return "regular"
    if kind == "footer":
        return "compact"
    spacing = DENSITY_SPACING.get(direction.density, "regular")
    if kind == archetype.emphasis and spacing == "regular":
        return "spacious"
    return spacing


def columns_for(kind: str, component: str, variant: str, direction: DesignDirection, signals: DesignSignals) -> str | None:
    if component != "ProductGrid":
        return None
    item = signals.sections.get(kind)
    count = item.count if item else 0
    if count <= 2 or count == 4 and variant == "cards":
        return "2"
    if count >= 8 and direction.layout_width == "wide":
        return "4"
    return "3"


def rule_layout(director: DesignDirectorInput, direction: DesignDirection, signals: DesignSignals) -> LayoutComposition:
    archetype = ARCHETYPES[direction.archetype]
    order = section_order(archetype, director, signals)
    tones = tone_plan(order, archetype)
    kinds = ["navbar", "hero", *order, *(["contact"] if "contact" in signals.sections else []), "footer"]

    hero_variant = choose_variant("hero", "Hero", archetype, direction, signals)
    sections = []
    for kind in kinds:
        component = choose_component(kind, archetype, signals)
        variant = hero_variant if kind == "hero" else choose_variant(kind, component, archetype, direction, signals, hero_variant)
        used = {s.variant for s in sections if s.component == component}
        if variant in used:
            scores = _variant_scores(kind, component, archetype, direction, signals)
            fresh = {v: s for v, s in scores.items() if v not in used and variant_issue(kind, component, v, signals, hero_variant) is None}
            if fresh:
                variant = _pick(fresh, signals, f"{kind}.{component}", jitter=0.5)
        sections.append(SectionLayout(
            kind=kind,
            component=component,
            variant=variant,
            tone=tones[kind],
            spacing=spacing_for(kind, direction, archetype),
            columns=columns_for(kind, component, variant, direction, signals),
            rationale=_section_reason(kind, component, variant, signals),
        ))
    lead = order[0] if order else "hero"
    return LayoutComposition(
        sections=sections,
        rationale=f"{archetype.label} layout that leads with {KIND_LABELS.get(lead, lead).lower()} to support {_goal(signals)}.",
    )


def _section_reason(kind: str, component: str, variant: str, signals: DesignSignals) -> str:
    item = signals.sections.get(kind)
    if item and item.count and kind != "contact":
        return f"{component} {variant} suits {item.count} {kind} item{'s' if item.count != 1 else ''}."
    if item and kind in ("hero", "contact") and not item.has_image:
        return f"{component} {variant} works without an image."
    return f"{component} {variant} matches the overall direction."

