
from typing import Any, Optional
from typing_extensions import TypedDict


class WebsiteGenerationState(TypedDict, total=False):

    # Input
    user_id: int
    business_id: int

    # Business information
    business_context: dict[str, Any]

    # User generation preferences
    generation_preferences: dict[str, Any]

    # AI workflow outputs
    business_analysis: dict[str, Any]
    website_plan: dict[str, Any]
    generated_content: dict[str, Any]
    design_specification: dict[str, Any]

    # Final website JSON
    website_output: dict[str, Any]

    # Validation and workflow tracking
    validation_errors: list[str]
    retry_count: int
    generation_status: str
    error_message: Optional[str]
