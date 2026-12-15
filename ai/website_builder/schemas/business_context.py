
from typing import Optional
from pydantic import BaseModel, Field


class BrandContext(BaseModel):
    theme: Optional[str] = None
    logo_url: Optional[str] = None
    cover_url: Optional[str] = None


class ContactContext(BaseModel):
    email: Optional[str] = None
    phone: Optional[str] = None
    address: Optional[str] = None


class ProductContext(BaseModel):
    id: int
    name: str
    description: Optional[str] = None
    category: Optional[str] = None
    price: Optional[float] = None
    currency: str = "INR"
    image_url: Optional[str] = None
    contact_url: Optional[str] = None


class ServiceContext(BaseModel):
    id: int
    name: str
    description: Optional[str] = None
    type: str = "service"
    price: Optional[float] = None
    currency: str = "INR"
    image_url: Optional[str] = None


class PortfolioContext(BaseModel):
    id: int
    title: str
    description: Optional[str] = None
    category: Optional[str] = None
    image_url: Optional[str] = None
    project_url: Optional[str] = None


class TestimonialContext(BaseModel):
    id: int
    customer_name: str
    feedback: str
    rating: Optional[int] = None
    photo_url: Optional[str] = None


class BusinessContext(BaseModel):
    business_id: int
    business_name: str
    username: str
    description: Optional[str] = None
    category: Optional[str] = None

    brand: BrandContext
    contact: ContactContext
    social_links: dict = Field(default_factory=dict)

    products: list[ProductContext] = Field(default_factory=list)
    services: list[ServiceContext] = Field(default_factory=list)
    portfolio: list[PortfolioContext] = Field(default_factory=list)
    testimonials: list[TestimonialContext] = Field(default_factory=list)


class BusinessContextResponse(BaseModel):
    business_context: BusinessContext
