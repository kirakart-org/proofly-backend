"""Business contexts and generated content used by the design engine tests."""

import copy

from ai.website_builder.schemas.website_content import WebsiteContent
from ai.website_builder.services.website_validator import validate_website_content

IMG = "https://cdn.prooflynk.test/{}.jpg"


def _context(**overrides) -> dict:
    base = {
        "business_id": 1,
        "business_name": "",
        "username": "demo",
        "description": None,
        "category": None,
        "brand": {"theme": "violet", "logo_url": None, "cover_url": None},
        "contact": {"email": None, "phone": None, "address": None},
        "social_links": {},
        "products": [],
        "services": [],
        "portfolio": [],
        "testimonials": [],
    }
    base.update(copy.deepcopy(overrides))
    return base


def bakery_context() -> dict:
    return _context(
        business_id=11,
        business_name="Flour & Fern",
        username="flourandfern",
        description="Small-batch breads and cakes baked in Indiranagar.",
        category="Bakery",
        brand={"theme": "amber", "logo_url": IMG.format("ff-logo"), "cover_url": IMG.format("ff-cover")},
        contact={"email": "hello@flourandfern.in", "phone": "+91 98450 12345", "address": "12 100 Feet Road, Bengaluru"},
        social_links={"instagram": "@flourandfern", "facebook": "https://facebook.com/flourandfern"},
        products=[
            {"id": 1, "name": "Millet Loaf", "description": "Ragi and wheat loaf.", "category": "Breads",
             "price": 220.0, "currency": "INR", "image_url": IMG.format("millet"), "contact_url": None},
            {"id": 2, "name": "Jaggery Brownie", "description": "Fudgy jaggery brownie.", "category": "Treats",
             "price": 95.5, "currency": "INR", "image_url": IMG.format("brownie"), "contact_url": None},
            {"id": 3, "name": "Mango Cheesecake", "description": None, "category": None,
             "price": None, "currency": "INR", "image_url": IMG.format("cheesecake"), "contact_url": None},
        ],
        testimonials=[
            {"id": 7, "customer_name": "Ananya Rao", "feedback": "The millet loaf is our weekend staple.",
             "rating": 5, "photo_url": IMG.format("ananya")},
            {"id": 8, "customer_name": "Kiran Shah", "feedback": "Lovely brownies.", "rating": None, "photo_url": None},
        ],
    )


def photographer_context() -> dict:
    return _context(
        business_id=12,
        business_name="Meera Lens",
        username="meeralens",
        description="Documentary wedding and portrait photography.",
        category="Photographer",
        brand={"theme": "violet", "logo_url": None, "cover_url": IMG.format("meera-cover")},
        contact={"email": "meera@meeralens.com", "phone": None, "address": "Kochi, Kerala"},
        social_links={"instagram": "https://www.instagram.com/meeralens", "website": "meeralens.com"},
        services=[
            {"id": 21, "name": "Wedding Coverage", "description": "Full-day coverage.", "type": "package",
             "price": 85000.0, "currency": "INR", "image_url": IMG.format("wedding")},
            {"id": 22, "name": "Portrait Session", "description": "One-hour outdoor session.", "type": "service",
             "price": 12000.0, "currency": "INR", "image_url": IMG.format("portrait")},
        ],
        portfolio=[
            {"id": 31, "title": "Backwater Vows", "description": "A lakeside wedding.", "category": "Wedding",
             "image_url": IMG.format("backwater"), "project_url": None},
            {"id": 32, "title": "Monsoon Portraits", "description": None, "category": "Portrait",
             "image_url": IMG.format("monsoon"), "project_url": None},
            {"id": 33, "title": "Fort Kochi", "description": None, "category": "Travel",
             "image_url": IMG.format("fortkochi"), "project_url": None},
        ],
        testimonials=[
            {"id": 41 + i, "customer_name": name, "feedback": f"Wonderful photos from {name}.", "rating": 5, "photo_url": None}
            for i, name in enumerate(("Riya", "Arjun", "Neha"))
        ],
    )


def agency_context() -> dict:
    return _context(
        business_id=13,
        business_name="Northwind Digital",
        username="northwind",
        description="Brand and web studio for growing companies.",
        category="Digital Agency",
        brand={"theme": "#3366ff bold", "logo_url": None, "cover_url": IMG.format("nw-cover")},
        contact={"email": "team@northwind.io", "phone": "+1 415 555 0132", "address": "San Francisco, CA"},
        social_links={"linkedin": "https://www.linkedin.com/company/northwind", "x": "northwind"},
        services=[
            {"id": 51, "name": "Brand Identity", "description": "Logos and guidelines.", "type": "service",
             "price": 4000.0, "currency": "USD", "image_url": IMG.format("brand")},
            {"id": 52, "name": "Web Design", "description": "Marketing websites.", "type": "service",
             "price": 7500.0, "currency": "USD", "image_url": IMG.format("web")},
            {"id": 53, "name": "SEO", "description": "Search optimisation.", "type": "retainer",
             "price": 1200.0, "currency": "USD", "image_url": IMG.format("seo")},
        ],
        portfolio=[
            {"id": 61, "title": "Lumen Rebrand", "description": "Identity refresh.", "category": "Branding",
             "image_url": IMG.format("lumen"), "project_url": "https://lumen.example/case"},
            {"id": 62, "title": "Orbit Site", "description": "Launch website.", "category": "Web",
             "image_url": IMG.format("orbit"), "project_url": None},
        ],
        testimonials=[
            {"id": 71, "customer_name": "Sam Lee", "feedback": "Northwind rebuilt our brand in six weeks.",
             "rating": 4, "photo_url": None},
        ],
    )


def items(records: list[dict], title: str = "name") -> list[dict]:
    return [{"id": r["id"], "title": r[title]} for r in records]


def content_for(context: dict, sections: list[dict], **extra) -> dict:
    raw = {
        "website_type": "single_page",
        "business_name": context["business_name"],
        "tagline": context.get("description"),
        "sections": sections,
        "seo_title": context["business_name"],
        "seo_description": context.get("description"),
        **extra,
    }
    parsed = WebsiteContent.model_validate(raw).model_dump()
    result = validate_website_content(parsed, context)
    assert result["is_valid"], result["errors"]
    return result["validated_content"]


def bakery_content(context: dict) -> dict:
    return content_for(context, [
        {"type": "hero", "eyebrow": "Indiranagar bakery", "headline": "Bread worth waking up for",
         "description": "Millet loaves and jaggery brownies from our Indiranagar kitchen.",
         "primary_cta": {"label": "See our bakes", "action": "scroll_to_products"},
         "secondary_cta": {"label": "Get in touch", "action": "scroll_to_contact"}},
        {"type": "product_catalog", "headline": "From our oven", "items": items(context["products"])},
        {"type": "about_us", "headline": "About Flour & Fern", "description": context["description"]},
        {"type": "customer_reviews", "headline": "What neighbours say",
         "items": items(context["testimonials"], "customer_name")},
        {"type": "contact_us", "headline": "Visit the bakery",
         "contact_items": [{"label": "Email", "value": "hello@flourandfern.in", "type": "email"}]},
    ])


def photographer_content(context: dict) -> dict:
    return content_for(context, [
        {"type": "hero_section", "headline": "Stories in natural light", "description": context["description"],
         "primary_cta": {"label": "View portfolio", "action": "scroll", "url": "#portfolio"}},
        {"type": "portfolio_projects", "headline": "Selected work", "items": items(context["portfolio"], "title")},
        {"type": "service_catalog", "headline": "Sessions", "items": items(context["services"])},
        {"type": "about_me", "headline": "Behind the lens", "description": context["description"]},
        {"type": "reviews", "headline": "Client words", "items": items(context["testimonials"], "customer_name")},
        {"type": "contact", "headline": "Book a date"},
    ])


def agency_content(context: dict) -> dict:
    return content_for(context, [
        {"type": "hero", "headline": "Brands built to grow", "description": context["description"],
         "primary_cta": {"label": "Start a project", "action": "contact"},
         "secondary_cta": {"label": "Our services", "action": "scroll_to_services"}},
        {"type": "services", "headline": "What we do", "items": items(context["services"])},
        {"type": "projects", "headline": "Case studies", "items": items(context["portfolio"], "title")},
        {"type": "testimonials", "headline": "Clients", "items": items(context["testimonials"], "customer_name")},
        {"type": "about", "headline": "Who we are", "description": context["description"]},
        {"type": "get_in_touch", "headline": "Let's talk"},
    ])


def mock_context() -> dict:
    return _context(
        business_id=15,
        business_name="Green Basket",
        username="greenbasket",
        description="Fresh groceries delivered across Pune.",
        category="Grocery",
        brand={"theme": {}, "logo_url": None, "cover_url": IMG.format("gb-cover")},
        contact={"email": "orders@greenbasket.in", "phone": "+91 98220 45678", "address": "Baner, Pune"},
        social_links={"instagram": "https://instagram.com/greenbasket"},
        products=[
            {"id": 10, "name": "Fresh Apples", "description": "Himachal apples, 1 kg.", "category": "Fruits",
             "price": 149.0, "currency": "INR", "image_url": IMG.format("apples"), "contact_url": None},
            {"id": 11, "name": "Basmati Rice", "description": "Aged basmati, 5 kg.", "category": "Staples",
             "price": 640.0, "currency": "INR", "image_url": IMG.format("rice"), "contact_url": None},
            {"id": 12, "name": "Paneer", "description": "Fresh paneer, 200 g.", "category": "Dairy",
             "price": 90.0, "currency": "INR", "image_url": None, "contact_url": None},
        ],
    )
