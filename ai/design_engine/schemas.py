"""Structured design decisions, validated against the shared component contract."""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from ai.design_engine.aliases import KIND_ALTERNATIVES, KIND_COMPONENTS
from ai.design_engine.contract import load_contract, variant_ids
from ai.design_engine.safety import contains_code
from ai.design_engine.sanitize import HEX_RE

# DesignDirection field -> contract theme token.
THEME_FIELDS = {
    "palette": "palette",
    "accent": "accent",
    "typography": "typography",
    "corners": "corners",
    "density": "density",
    "layout_width": "layoutWidth",
    "image_treatment": "imageStyle",
}


def theme_options(field: str) -> list[str]:
    return list(load_contract()["theme"][THEME_FIELDS[field]].get("options", []))


def _prose(value: str) -> str:
    if contains_code(value):
        raise ValueError("Design text cannot contain markup or code.")
    return value


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class DesignPreferences(_Strict):
    style: str | None = None
    archetype: str | None = None
    theme: dict[str, str] = Field(default_factory=dict)
    variants: dict[str, str] = Field(default_factory=dict)
    section_order: list[str] = Field(default_factory=list)
    notes: str | None = None


class PresetSummary(_Strict):
    name: str
    theme: dict[str, str]


class DesignDirectorInput(_Strict):
    business_analysis: dict[str, Any] = Field(default_factory=dict)
    business_category: str = ""
    target_audience: list[str] = Field(default_factory=list)
    business_objective: str = ""
    brand_personality: list[str] = Field(default_factory=list)
    existing_theme: str = ""
    preferences: DesignPreferences = Field(default_factory=DesignPreferences)
    available_presets: list[PresetSummary] = Field(default_factory=list)


class DesignDirection(_Strict):
    archetype: str
    palette: str
    accent: str = ""
    typography: str
    corners: str
    density: str
    layout_width: str
    image_treatment: str
    rationale: str = Field(min_length=1, max_length=600)

    @field_validator("palette", "typography", "corners", "density", "layout_width", "image_treatment")
    @classmethod
    def _allowed_token(cls, value: str, info) -> str:
        allowed = theme_options(info.field_name)
        if value not in allowed:
            raise ValueError(f"{value!r} is not a valid {info.field_name}. Allowed: {', '.join(allowed)}.")
        return value

    @field_validator("accent")
    @classmethod
    def _accent(cls, value: str) -> str:
        if value and not HEX_RE.match(value):
            raise ValueError(f"{value!r} is not a #RRGGBB colour.")
        return value

    @field_validator("archetype")
    @classmethod
    def _archetype(cls, value: str) -> str:
        from ai.design_engine.archetypes import ARCHETYPES

        if value not in ARCHETYPES:
            raise ValueError(f"Unknown design archetype {value!r}.")
        return value

    @field_validator("rationale")
    @classmethod
    def _rationale(cls, value: str) -> str:
        return _prose(value)

    def theme(self) -> dict[str, str]:
        return {token: getattr(self, field) for field, token in THEME_FIELDS.items()}


class SectionLayout(_Strict):
    kind: str
    component: str
    variant: str
    tone: str
    spacing: str
    columns: str | None = None
    rationale: str = Field(default="", max_length=300)

    @field_validator("rationale")
    @classmethod
    def _rationale(cls, value: str) -> str:
        return _prose(value)

    @model_validator(mode="after")
    def _contract(self) -> "SectionLayout":
        contract = load_contract()
        if self.kind not in KIND_COMPONENTS:
            raise ValueError(f"Unknown section kind {self.kind!r}.")
        if self.component not in KIND_ALTERNATIVES[self.kind]:
            raise ValueError(f"{self.component!r} cannot render {self.kind}.")
        if self.variant not in variant_ids(self.component):
            raise ValueError(f"{self.variant!r} is not a {self.component} variant.")
        if self.tone not in contract["sectionBase"]["tone"]:
            raise ValueError(f"{self.tone!r} is not a valid tone.")
        if self.spacing not in contract["sectionBase"]["spacing"]:
            raise ValueError(f"{self.spacing!r} is not a valid spacing.")
        if self.columns is not None:
            allowed = contract["components"]["ProductGrid"]["properties"]["columns"]["options"]
            if self.component != "ProductGrid" or self.columns not in allowed:
                raise ValueError(f"{self.columns!r} is not a valid column count for {self.component}.")
        return self


class LayoutComposition(_Strict):
    sections: list[SectionLayout] = Field(min_length=3)
    rationale: str = Field(min_length=1, max_length=600)

    @field_validator("rationale")
    @classmethod
    def _rationale(cls, value: str) -> str:
        return _prose(value)

    @model_validator(mode="after")
    def _order(self) -> "LayoutComposition":
        kinds = [s.kind for s in self.sections]
        if len(set(kinds)) != len(kinds):
            raise ValueError("Layout sections must be unique.")
        if kinds[:2] != ["navbar", "hero"] or kinds[-1] != "footer":
            raise ValueError("Layout must start with navbar and hero and end with footer.")
        if "contact" in kinds and kinds[-2] != "contact":
            raise ValueError("Contact must come directly before the footer.")
        return self

    def variant_for(self, kind: str) -> str | None:
        return next((s.variant for s in self.sections if s.kind == kind), None)


class DesignRepair(_Strict):
    path: str
    rejected: str
    replacement: str
    reason: str


class DesignSpecification(_Strict):
    contract_version: str
    source: Literal["ai", "rules"]
    direction: DesignDirection
    layout: LayoutComposition
    repairs: list[DesignRepair] = Field(default_factory=list)
