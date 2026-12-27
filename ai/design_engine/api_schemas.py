"""Request and response models for the Studio generation API."""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from ai.design_engine.aliases import KIND_ALTERNATIVES, KIND_COMPONENTS, resolve_kind
from ai.design_engine.archetypes import ARCHETYPES
from ai.design_engine.contract import component_names, variant_ids
from ai.design_engine.safety import contains_code
from ai.design_engine.sanitize import HEX_RE
from ai.design_engine.schemas import THEME_FIELDS, DesignSpecification, theme_options

PROMPT_MIN = 3
PROMPT_MAX = 600


def _plain(value: str, label: str) -> str:
    cleaned = " ".join(value.split())
    if contains_code(cleaned):
        raise ValueError(f"{label} cannot contain code or markup.")
    return cleaned


class StudioPreferences(BaseModel):
    model_config = ConfigDict(extra="forbid")

    style: str | None = Field(default=None, max_length=120)
    archetype: str | None = None
    theme: dict[str, str] = Field(default_factory=dict)
    variants: dict[str, str] = Field(default_factory=dict)
    section_order: list[str] = Field(default_factory=list, max_length=10)

    @field_validator("style")
    @classmethod
    def _style(cls, value: str | None) -> str | None:
        return (_plain(value, "Style") or None) if value is not None else None

    @field_validator("archetype")
    @classmethod
    def _archetype(cls, value: str | None) -> str | None:
        if value is not None and value not in ARCHETYPES:
            raise ValueError(f"Unknown design direction. Allowed: {', '.join(ARCHETYPES)}.")
        return value

    @field_validator("theme")
    @classmethod
    def _theme(cls, value: dict[str, str]) -> dict[str, str]:
        for key, token in value.items():
            if key not in THEME_FIELDS:
                raise ValueError(f"Unknown theme option. Allowed: {', '.join(THEME_FIELDS)}.")
            if key == "accent":
                if not HEX_RE.match(token):
                    raise ValueError("Accent must be a #RRGGBB colour.")
            elif token not in theme_options(key):
                raise ValueError(f"Invalid {key}. Allowed: {', '.join(theme_options(key))}.")
        return value

    @field_validator("variants")
    @classmethod
    def _variants(cls, value: dict[str, str]) -> dict[str, str]:
        for key, variant in value.items():
            if key in component_names():
                allowed = set(variant_ids(key))
            else:
                kind = resolve_kind(key)
                if kind is None:
                    raise ValueError("Unknown component in variant preferences.")
                allowed = {v for c in KIND_ALTERNATIVES[kind] for v in variant_ids(c)}
            if variant not in allowed:
                raise ValueError(f"Invalid variant for {key}.")
        return value

    @field_validator("section_order")
    @classmethod
    def _order(cls, value: list[str]) -> list[str]:
        order = []
        for entry in value:
            kind = entry if entry in KIND_COMPONENTS else resolve_kind(entry)
            if kind is None:
                raise ValueError("Unknown section in section_order.")
            if kind not in order:
                order.append(kind)
        return order


class StudioGenerationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    business_id: int = Field(gt=0)
    prompt: str = Field(max_length=PROMPT_MAX * 2)
    preferences: StudioPreferences = Field(default_factory=StudioPreferences)

    @field_validator("prompt")
    @classmethod
    def _prompt(cls, value: str) -> str:
        cleaned = _plain(value, "The design prompt")
        if len(cleaned) < PROMPT_MIN:
            raise ValueError(f"Describe the website you want in at least {PROMPT_MIN} characters.")
        if len(cleaned) > PROMPT_MAX:
            raise ValueError(f"Keep the design prompt under {PROMPT_MAX} characters.")
        if not any(c.isalpha() for c in cleaned):
            raise ValueError("Describe the website you want in words.")
        return cleaned

    @model_validator(mode="before")
    @classmethod
    def _null_preferences(cls, data: Any) -> Any:
        if isinstance(data, dict) and data.get("preferences") is None:
            return {**data, "preferences": {}}
        return data

    def design_preferences(self) -> dict:
        return {**self.preferences.model_dump(exclude_none=True), "notes": self.prompt}


class StudioGenerationResponse(BaseModel):
    success: Literal[True] = True
    generation_id: str
    session_id: int
    business_id: int
    status: Literal["completed"] = "completed"
    ai_mode: Literal["mock", "live"]
    studio_data: dict[str, Any]
    design_specification: DesignSpecification
    warnings: list[dict[str, Any]] = Field(default_factory=list)
    credits_deducted: int
    wallet: dict[str, int]
    replayed: bool = False
