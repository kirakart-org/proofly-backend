"""Deterministic theme and layout selection constrained by the component contract."""

import re
from dataclasses import dataclass, field

from ai.design_engine.aliases import KIND_COMPONENTS, resolve_kind
from ai.design_engine.contract import component_names, get_component, load_contract, variant_ids
from ai.design_engine.issues import IssueLog
from ai.design_engine.sanitize import HEX_RE, text


@dataclass(frozen=True)
class DesignPreset:
    name: str
    theme: dict
    variants: dict
    tones: dict = field(default_factory=dict)
    spacing: str = "regular"


# Mirrors the sample sites in the frontend's src/studio/templates/sites.ts.
PRESETS = {
    "bakery": DesignPreset(
        name="bakery",
        theme={
            "palette": "hearth", "accent": "", "typography": "editorial", "corners": "soft",
            "density": "regular", "layoutWidth": "narrow", "imageStyle": "warm",
        },
        variants={
            "navbar": "centered", "hero": "asymmetric", "products": "horizontal", "services": "menu",
            "about": "reversed", "portfolio": "collage", "testimonials": "quote",
            "contact": "centered", "footer": "wordmark",
        },
        tones={"about": "muted", "testimonials": "inverse", "contact": "muted", "footer": "inverse"},
        spacing="spacious",
    ),
    "photographer": DesignPreset(
        name="photographer",
        theme={
            "palette": "noir", "accent": "", "typography": "cinematic", "corners": "sharp",
            "density": "airy", "layoutWidth": "wide", "imageStyle": "cinematic",
        },
        variants={
            "navbar": "transparent", "hero": "fullscreen", "products": "two-column", "services": "two-column",
            "about": "centered", "portfolio": "masonry", "testimonials": "carousel",
            "contact": "split", "footer": "centered",
        },
        tones={"about": "muted", "testimonials": "muted", "footer": "muted"},
    ),
    "agency": DesignPreset(
        name="agency",
        theme={
            "palette": "volt", "accent": "", "typography": "bold", "corners": "round",
            "density": "compact", "layoutWidth": "standard", "imageStyle": "vivid",
        },
        variants={
            "navbar": "announcement", "hero": "centered", "products": "three-column", "services": "three-column",
            "about": "split", "portfolio": "grid", "testimonials": "cards",
            "contact": "cards", "footer": "columns",
        },
        tones={"products": "muted", "services": "muted", "testimonials": "accent", "about": "inverse", "footer": "inverse"},
        spacing="spacious",
    ),
    "default": DesignPreset(
        name="default",
        theme={
            "palette": "coastal", "accent": "", "typography": "modern", "corners": "soft",
            "density": "regular", "layoutWidth": "standard", "imageStyle": "natural",
        },
        variants={
            "navbar": "classic", "hero": "split", "products": "three-column", "services": "three-column",
            "about": "split", "portfolio": "grid", "testimonials": "cards",
            "contact": "centered", "footer": "columns",
        },
        tones={"products": "muted", "services": "muted", "testimonials": "inverse", "footer": "inverse"},
    ),
}

_PRESET_KEYWORDS = [
    ("bakery", r"\b(bak(e|er|ers|ery|eries|ing|ehouse)|patisserie|pastr(y|ies)|cafe|café|coffee|restaurant|food|catering|confection\w*|desserts?|cakes?)\b"),
    ("photographer", r"\b(photograph\w*|videograph\w*|filmmak\w*|cinematograph\w*|portraits?)\b"),
    ("agency", r"\b(agency|marketing|software|saas|startup|web design|web develop\w*|digital|branding|consult\w*|tech|technology|it services)\b"),
]

# Named brand colours used by the existing Prooflynk builder.
_BRAND_COLORS = {
    "forest": "#2f765c",
    "ocean": "#2876a8",
    "rose": "#ba5575",
    "amber": "#a76b21",
}


def select_preset(context: dict, analysis: dict | None = None) -> DesignPreset:
    analysis = analysis if isinstance(analysis, dict) else {}
    for source in (context.get("category"), analysis.get("business_type"), analysis.get("industry")):
        value = text(source).lower()
        if not value:
            continue
        for name, pattern in _PRESET_KEYWORDS:
            if re.search(pattern, value):
                return PRESETS[name]
    return PRESETS["default"]


def brand_accent(brand_theme: object) -> str:
    value = text(brand_theme)
    match = re.search(r"#[0-9a-fA-F]{6}\b", value)
    if match:
        return match.group(0).lower()
    for token in re.split(r"[\s,:|/]+", value.lower()):
        if token in _BRAND_COLORS:
            return _BRAND_COLORS[token]
    return ""


@dataclass
class DesignChoice:
    preset: DesignPreset
    theme: dict
    variants: dict
    overridden: set
    layout: dict = field(default_factory=dict)


def resolve_design(context: dict, design: dict | None, analysis: dict | None, log: IssueLog) -> DesignChoice:
    if design is None:
        design = {}
    elif not isinstance(design, dict):
        log.error("invalid_design", "design", "Design overrides must be an object.")
        design = {}
    contract = load_contract()

    for key in design:
        if key not in ("preset", "theme", "variants"):
            log.error("invalid_design", f"design.{key}", f"Unknown design option {key!r}. Allowed: preset, theme, variants.")

    def mapping(key: str) -> dict:
        value = design.get(key)
        if value is None:
            return {}
        if not isinstance(value, dict):
            log.error("invalid_design", f"design.{key}", f"design.{key} must be an object.")
            return {}
        return value

    preset_name = design.get("preset")
    if preset_name is None:
        preset = select_preset(context, analysis)
    elif isinstance(preset_name, str) and preset_name in PRESETS:
        preset = PRESETS[preset_name]
    else:
        log.error("invalid_preset", "design.preset", f"Unknown design preset {preset_name!r}. Allowed: {', '.join(PRESETS)}.")
        preset = select_preset(context, analysis)

    theme = dict(preset.theme)
    brand = context.get("brand") if isinstance(context.get("brand"), dict) else {}
    accent = brand_accent(brand.get("theme"))
    if accent:
        theme["accent"] = accent

    for key, value in mapping("theme").items():
        spec = contract["theme"].get(key)
        path = f"design.theme.{key}"
        if spec is None:
            log.error("unknown_theme_token", path, f"Unknown theme token {key!r}. Allowed: {', '.join(contract['theme'])}.")
        elif "options" in spec and value not in spec["options"]:
            log.error("invalid_theme_token", path, f"{value!r} is not a valid {key}. Allowed: {', '.join(spec['options'])}.")
        elif spec.get("format") == "color" and value != "" and not (isinstance(value, str) and HEX_RE.match(value)):
            log.error("invalid_theme_token", path, f"{value!r} is not a #RRGGBB colour.")
        else:
            theme[key] = value

    variants = dict(preset.variants)
    overridden: set[str] = set()
    for key, value in mapping("variants").items():
        path = f"design.variants.{key}"
        if key in component_names():
            kinds = [k for k, c in KIND_COMPONENTS.items() if c == key]
        else:
            kind = resolve_kind(key)
            kinds = [kind] if kind else []
        if not kinds:
            log.error("unknown_component", path, f"Unknown component {key!r}. Registered: {', '.join(component_names())}.")
            continue
        component = KIND_COMPONENTS[kinds[0]]
        allowed = variant_ids(component)
        if value not in allowed:
            legacy = get_component(component)["legacyVariants"].get(value) if isinstance(value, str) else None
            hint = f" Did you mean {legacy!r}?" if legacy else ""
            log.error("invalid_variant", path, f"{value!r} is not a {component} variant. Allowed: {', '.join(allowed)}.{hint}")
            continue
        for kind in kinds:
            variants[kind] = value
            overridden.add(kind)

    return DesignChoice(preset, theme, variants, overridden)
