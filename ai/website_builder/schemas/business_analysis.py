
from pydantic import BaseModel, Field


class BusinessAnalysis(BaseModel):
    business_type: str
    industry: str
    target_audience: list[str] = Field(default_factory=list)
    business_objective: str
    primary_offerings: list[str] = Field(default_factory=list)
    brand_personality: list[str] = Field(default_factory=list)
    recommended_sections: list[str] = Field(default_factory=list)
    excluded_content: list[str] = Field(default_factory=list)
    missing_information: list[str] = Field(default_factory=list)
    reasoning: str
