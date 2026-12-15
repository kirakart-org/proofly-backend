
from typing import Any, Optional

from pydantic import BaseModel, Field, AliasChoices


class ButtonContent(BaseModel):
    label: str
    action: str = "contact"
    url: Optional[str] = None


class WebsiteItem(BaseModel):
    id: Optional[int] = None

    title: str = Field(
        validation_alias=AliasChoices("title", "name")
    )

    description: Optional[str] = None
    image_url: Optional[str] = None
    price: Optional[float] = None
    currency: Optional[str] = None
    category: Optional[str] = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class WebsiteContactItem(BaseModel):
    label: str
    value: str
    type: Optional[str] = None


class WebsiteSectionContent(BaseModel):
    type: str
    visible: bool = True

    eyebrow: Optional[str] = None
    headline: Optional[str] = None
    description: Optional[str] = None

    primary_cta: Optional[ButtonContent] = None
    secondary_cta: Optional[ButtonContent] = None

    items: list[WebsiteItem] = Field(default_factory=list)

    contact_items: list[WebsiteContactItem] = Field(
        default_factory=list
    )

    content: dict[str, Any] = Field(default_factory=dict)


class WebsiteContent(BaseModel):
    website_type: str = "single_page"
    business_name: str
    tagline: Optional[str] = None

    sections: list[WebsiteSectionContent] = Field(
        default_factory=list
    )

    seo_title: Optional[str] = None
    seo_description: Optional[str] = None
