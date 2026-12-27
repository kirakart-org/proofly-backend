"""Extracts the business signals that drive design decisions."""

import hashlib
import re
from dataclasses import dataclass, field

from ai.design_engine.aliases import KIND_COMPONENTS, resolve_kind
from ai.design_engine.business import Business
from ai.design_engine.contract import component_names
from ai.design_engine.design import PRESETS
from ai.design_engine.safety import plain_text
from ai.design_engine.sanitize import text
from ai.design_engine.schemas import DesignDirectorInput, DesignPreferences, PresetSummary

INDUSTRIES = [
    ("bakery", r"bak(e|er|ers|ery|eries|ing|ehouse)|patisserie|pastr(y|ies)|cafe|café|coffee|confection\w*|desserts?|cakes?|artisan|handmade|crafts?"),
    ("restaurant", r"restaurants?|bistro|diner|dining|eatery|pizzeria|pizza|grill|kitchen|catering|caterer|food|bar|pub|cuisine|trattoria|cloud kitchen"),
    ("photography", r"photograph\w*|videograph\w*|filmmak\w*|cinematograph\w*|portraits?|films?|wedding films?"),
    ("freelancer", r"freelanc\w*|independent|solo|self[- ]employed|consultant|contractor|copywriter|illustrator|personal brand|creator|coach"),
    ("agency", r"agency|marketing|software|saas|startup|web design|web develop\w*|digital|branding|tech|technology|it services|studio"),
    ("wellness", r"wellness|spa|salon|beauty|yoga|fitness|skincare|cosmetics?|florist|flowers?|therapy|massage|boutique|fashion|jewel\w*"),
    ("retail", r"retail|shop|store|e-?commerce|grocery|groceries|supermarket|marketplace|products?|electronics"),
    ("professional", r"law|legal|accounting|finance|financial|real estate|clinic|dental|insurance|consulting|education|school"),
]

TRAITS = {
    "luxury": r"luxur\w*|premium|exclusive|high[- ]end|upscale|bespoke|elegant|elegan\w*|refined|sophisticat\w*|affluent|fine dining|editorial|cinematic",
    "bold": r"bold|energetic|vibrant|playful|youth\w*|young|gen ?z|disrupt\w*|fun|edgy|dynamic|loud",
    "minimal": r"minimal\w*|clean|simple|understated|restrained|calm|quiet|serene|zen",
    "warm": r"warm|cozy|cosy|friendly|neighbou?r\w*|homely|family|families|rustic|handcrafted|handmade|artisan|local",
    "professional": r"professional|corporate|enterprise|b2b|business(es)?|executives?|trust\w*|reliable|formal",
    "creative": r"creative|artistic|artsy|expressive|experimental|imaginative|designers?",
    "modern": r"modern|contemporary|sleek|tech\w*|innovative|digital",
    "classic": r"classic|traditional|timeless|heritage|vintage",
    "dark": r"dark|moody|noir|night",
}

OBJECTIVES = {
    "sell": r"sell|sales?|shop\w*|purchas\w*|buy|orders?|ordering|browse|browsing|products?|menu|revenue|e-?commerce",
    "showcase": r"showcas\w*|portfolio|display|gallery|exhibit|work samples?|case stud\w*|impress",
    "leads": r"leads?|enquir\w*|inquir\w*|book\w*|reserv\w*|quotes?|clients?|contact|consult\w*|appointments?|hire|hiring|projects?",
    "trust": r"trust|credib\w*|reputation|authority|reviews?|social proof|confidence",
    "awareness": r"awareness|brand\w*|introduce|visib\w*|presence|story|about",
}


def _matches(pattern: str, value: str) -> bool:
    return bool(re.search(rf"\b(?:{pattern})\b", value, re.IGNORECASE))


def _strings(value: object) -> list[str]:
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list):
        return []
    return [t for t in (text(v) for v in value) if t]


def detect_industry(*sources: str) -> str:
    for source in sources:
        if not source:
            continue
        for name, pattern in INDUSTRIES:
            if _matches(pattern, source):
                return name
    return "general"


def detect_traits(*sources: str) -> set[str]:
    joined = " ".join(s for s in sources if s)
    return {name for name, pattern in TRAITS.items() if _matches(pattern, joined)}


def detect_objective(*sources: str) -> str:
    for source in sources:
        if not source:
            continue
        found = []
        for name, pattern in OBJECTIVES.items():
            match = re.search(rf"\b(?:{pattern})\b", source, re.IGNORECASE)
            if match:
                found.append((match.start(), name))
        if found:
            return min(found)[1]
    return "awareness"


_PREF_THEME_KEYS = {
    "palette": "palette",
    "accent": "accent",
    "accent_color": "accent",
    "typography": "typography",
    "font": "typography",
    "corners": "corners",
    "density": "density",
    "layout_width": "layout_width",
    "layoutWidth": "layout_width",
    "image_treatment": "image_treatment",
    "image_style": "image_treatment",
    "imageStyle": "image_treatment",
}


def parse_preferences(raw: object) -> DesignPreferences:
    """Read design preferences from the free-form generation_preferences dict."""
    if isinstance(raw, DesignPreferences):
        return raw
    if not isinstance(raw, dict):
        return DesignPreferences()
    nested = raw.get("design") if isinstance(raw.get("design"), dict) else {}
    source = {**raw, **nested}

    theme: dict[str, str] = {}
    theme_source = source.get("theme") if isinstance(source.get("theme"), dict) else {}
    for container in (source, theme_source):
        for key, field_name in _PREF_THEME_KEYS.items():
            value = text(container.get(key))
            if value:
                theme[field_name] = value

    variants: dict[str, str] = {}
    raw_variants = source.get("variants") if isinstance(source.get("variants"), dict) else {}
    for key, value in raw_variants.items():
        value = text(value)
        if not value:
            continue
        if key in component_names():
            for kind, component in KIND_COMPONENTS.items():
                if component == key:
                    variants[kind] = value
        else:
            kind = resolve_kind(key)
            if kind:
                variants[kind] = value

    order: list[str] = []
    for entry in _strings(source.get("section_order")):
        kind = resolve_kind(entry)
        if kind and kind not in order:
            order.append(kind)

    style = plain_text(source.get("design_style") or source.get("style") or source.get("mood"), 120)
    archetype = plain_text(source.get("archetype") or source.get("preset"), 60)
    notes = plain_text(source.get("notes") or source.get("design_notes"), 600)
    return DesignPreferences(
        style=style or None,
        archetype=archetype or None,
        theme=theme,
        variants=variants,
        section_order=order,
        notes=notes or None,
    )


def available_presets() -> list[PresetSummary]:
    return [PresetSummary(name=p.name, theme=dict(p.theme)) for p in PRESETS.values()]


def build_director_input(state: dict) -> DesignDirectorInput:
    business = Business.from_context(state.get("business_context"))
    analysis = state.get("business_analysis") if isinstance(state.get("business_analysis"), dict) else {}
    plan = state.get("website_plan") if isinstance(state.get("website_plan"), dict) else {}
    brand = business.raw.get("brand") if isinstance(business.raw.get("brand"), dict) else {}
    return DesignDirectorInput(
        business_analysis=analysis,
        business_category=business.category,
        target_audience=_strings(analysis.get("target_audience")) or _strings(plan.get("target_audience")),
        business_objective=text(analysis.get("business_objective")) or text(plan.get("primary_goal")),
        brand_personality=_strings(analysis.get("brand_personality")),
        existing_theme=text(brand.get("theme")),
        preferences=parse_preferences(state.get("design_preferences") or state.get("generation_preferences")),
        available_presets=available_presets(),
    )


@dataclass
class SectionInventory:
    kind: str
    count: int = 0
    images: int = 0
    has_image: bool = False
    has_secondary_image: bool = False
    has_body: bool = False
    described: int = 0
    priced: int = 0
    headline_length: int = 0


@dataclass
class DesignSignals:
    seed: str
    industry: str
    objective: str
    traits: set[str]
    preferred_traits: set[str]
    product_count: int
    service_count: int
    portfolio_images: int
    testimonial_count: int
    image_count: int
    has_cover: bool
    sections: dict[str, SectionInventory] = field(default_factory=dict)
    content_order: list[str] = field(default_factory=list)
    has_announcement: bool = False

    def jitter(self, key: str, option: str) -> float:
        digest = hashlib.sha256(f"{self.seed}|{key}|{option}".encode()).digest()
        return int.from_bytes(digest[:4], "big") / 2**32

    def summary(self) -> dict:
        return {
            "industry": self.industry,
            "objective": self.objective,
            "traits": sorted(self.traits),
            "preferred_traits": sorted(self.preferred_traits),
            "products": self.product_count,
            "services": self.service_count,
            "portfolio_images": self.portfolio_images,
            "testimonials": self.testimonial_count,
            "available_images": self.image_count,
            "has_cover_image": self.has_cover,
        }


def build_signals(state: dict, director: DesignDirectorInput) -> DesignSignals:
    from ai.design_engine.converter import inspect_sections
    from ai.design_engine.sanitize import image_url

    business = Business.from_context(state.get("business_context"))
    analysis = director.business_analysis
    plan = state.get("website_plan") if isinstance(state.get("website_plan"), dict) else {}
    business_type, industry = text(analysis.get("business_type")), text(analysis.get("industry"))
    prefs = director.preferences

    signals = DesignSignals(
        seed=f"{business.raw.get('business_id', '')}|{business.name}|{business.category}",
        industry=detect_industry(director.business_category, business_type, industry, business.description),
        objective=detect_objective(director.business_objective, text(plan.get("primary_goal"))),
        traits=detect_traits(
            director.business_category,
            business_type,
            industry,
            business.description,
            " ".join(director.target_audience),
            " ".join(director.brand_personality),
            director.existing_theme,
            text(plan.get("design_direction")),
        ),
        preferred_traits=detect_traits(prefs.style or "", prefs.notes or ""),
        product_count=len(business.products),
        service_count=len(business.services),
        portfolio_images=sum(1 for p in business.portfolio.values() if image_url(p.get("image_url"))),
        testimonial_count=len(business.testimonials),
        image_count=len(business.image_pool()),
        has_cover=bool(business.cover),
        has_announcement=bool(business.category),
    )

    content = state.get("generated_content")
    if isinstance(content, dict):
        for section in inspect_sections(content, business.raw, plan or None):
            props, kind = section.props, section.kind
            if kind == "navbar":
                signals.has_announcement = signals.has_announcement or bool(text(section.source.get("headline")))
                continue
            if kind == "footer":
                continue
            item = SectionInventory(kind, headline_length=len(props.get("title", "")))
            if kind in ("products", "services"):
                rows = props["products"]
                item.count = len(rows)
                item.images = sum(1 for r in rows if r["image"])
                item.described = sum(1 for r in rows if r["description"])
                item.priced = sum(1 for r in rows if r["price"])
                item.has_body = bool(props["description"] or business.description)
            elif kind == "portfolio":
                rows = props["images"]
                item.count = item.images = len(rows)
                by_image = {image_url(r.get("image_url")): r for r in business.portfolio.values()}
                item.described = sum(1 for r in rows if text(by_image.get(r["image"], {}).get("description")))
            elif kind == "testimonials":
                item.count = len(props["testimonials"])
            else:
                item.has_image = bool(props.get("image"))
                item.has_secondary_image = bool(props.get("secondaryImage"))
                if kind == "contact":
                    item.count = sum(1 for k in ("email", "phone", "address") if props[k])
            signals.sections[kind] = item
            signals.content_order.append(kind)
    return signals


__all__ = ["DesignSignals", "SectionInventory", "build_director_input", "build_signals", "parse_preferences"]
