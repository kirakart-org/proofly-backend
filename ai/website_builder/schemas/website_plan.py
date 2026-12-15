
from pydantic import BaseModel, Field


class WebsiteSectionPlan(BaseModel):
    type: str
    priority: int = 1
    purpose: str
    content_source: list[str] = Field(default_factory=list)
    required: bool = True


class WebsitePlan(BaseModel):
    website_type: str = "single_page"

    design_direction: str
    design_description: str

    target_audience: list[str] = Field(default_factory=list)

    primary_goal: str

    sections: list[WebsiteSectionPlan] = Field(
        default_factory=list
    )

    optional_sections: list[WebsiteSectionPlan] = Field(
        default_factory=list
    )

    excluded_sections: list[WebsiteSectionPlan] = Field(
        default_factory=list
    )

    missing_information: list[str] = Field(
        default_factory=list
    )
