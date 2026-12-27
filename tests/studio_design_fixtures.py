"""Business scenarios for the Studio design generation tests."""

from tests.design_engine_fixtures import IMG, _context, agency_content, agency_context, bakery_context, content_for, items, photographer_context


def _analysis(business_type, industry, audience, objective, personality):
    return {
        "business_type": business_type,
        "industry": industry,
        "target_audience": audience,
        "business_objective": objective,
        "primary_offerings": [],
        "brand_personality": personality,
        "recommended_sections": [],
        "excluded_content": [],
        "missing_information": [],
        "reasoning": "Test fixture.",
    }


def _state(context, analysis, content, preferences=None):
    return {
        "user_id": 1,
        "business_id": context["business_id"],
        "business_context": context,
        "business_analysis": analysis,
        "generated_content": content,
        "generation_preferences": preferences or {},
        "generation_status": "content_validated",
        "validation_errors": [],
    }


def _sections(context, order, hero_cta="contact"):
    sections = [{"type": "hero", "headline": context["business_name"], "description": context["description"],
                 "primary_cta": {"label": "Get started", "action": hero_cta}}]
    for kind in order:
        if kind == "products":
            sections.append({"type": "products", "headline": "Our products", "items": items(context["products"])})
        elif kind == "services":
            sections.append({"type": "services", "headline": "Our services", "items": items(context["services"])})
        elif kind == "portfolio":
            sections.append({"type": "portfolio", "headline": "Our work", "items": items(context["portfolio"], "title")})
        elif kind == "testimonials":
            sections.append({"type": "testimonials", "headline": "Reviews", "items": items(context["testimonials"], "customer_name")})
        elif kind == "about":
            sections.append({"type": "about", "headline": "About us", "description": context["description"]})
    sections.append({"type": "contact", "headline": "Contact us"})
    return content_for(context, sections)


def artisan_bakery():
    ctx = bakery_context()
    ctx["category"] = "Artisan Bakery"
    ctx["products"].append({"id": 4, "name": "Cinnamon Knot", "description": "Buttery cinnamon pastry.", "category": "Pastries",
                            "price": 120.0, "currency": "INR", "image_url": IMG.format("knot"), "contact_url": None})
    ctx["portfolio"] = [
        {"id": 90 + i, "title": t, "description": None, "category": None, "image_url": IMG.format(f"ff-{i}"), "project_url": None}
        for i, t in enumerate(("Morning bake", "The counter", "Wedding cake"))
    ]
    analysis = _analysis("Artisan bakery", "Food and beverage", ["Neighbourhood families"],
                         "Sell fresh breads and pastries", ["Warm", "Handmade", "Friendly"])
    return _state(ctx, analysis, _sections(ctx, ["about", "testimonials", "products", "portfolio"]))


def luxury_photographer():
    ctx = photographer_context()
    ctx["category"] = "Luxury Photographer"
    ctx["description"] = "Editorial luxury wedding photography."
    ctx["portfolio"] += [
        {"id": 40 + i, "title": f"Series {i}", "description": None, "category": "Wedding", "image_url": IMG.format(f"lux-{i}"), "project_url": None}
        for i in range(6)
    ]
    analysis = _analysis("Luxury wedding photographer", "Photography", ["Affluent couples"],
                         "Showcase a premium portfolio", ["Elegant", "Cinematic", "Exclusive"])
    return _state(ctx, analysis, _sections(ctx, ["services", "about", "testimonials", "portfolio"]))


def digital_agency():
    ctx = agency_context()
    analysis = _analysis("Digital agency", "Marketing", ["Startup founders"],
                         "Generate leads for new projects", ["Bold", "Energetic", "Modern"])
    return _state(ctx, analysis, agency_content(ctx))


def restaurant():
    dishes = ["Dal Makhani", "Paneer Tikka", "Butter Naan", "Biryani", "Gulab Jamun", "Lassi", "Chole", "Raita", "Kulfi"]
    ctx = _context(
        business_id=21,
        business_name="Saffron Table",
        username="saffrontable",
        description="A neighbourhood restaurant serving North Indian classics.",
        category="Restaurant",
        brand={"theme": "violet", "logo_url": None, "cover_url": IMG.format("st-cover")},
        contact={"email": "book@saffrontable.in", "phone": "+91 98100 22334", "address": "Hauz Khas, New Delhi"},
        social_links={"instagram": "saffrontable"},
        products=[
            {"id": 100 + i, "name": d, "description": f"House {d.lower()}.", "category": "Menu", "price": 150.0 + i * 40,
             "currency": "INR", "image_url": IMG.format(f"dish-{i}"), "contact_url": None}
            for i, d in enumerate(dishes)
        ],
        portfolio=[
            {"id": 120 + i, "title": t, "description": None, "category": None, "image_url": IMG.format(f"st-{i}"), "project_url": None}
            for i, t in enumerate(("Dining room", "Open kitchen", "Terrace", "Chef's table"))
        ],
        testimonials=[
            {"id": 130 + i, "customer_name": n, "feedback": "A memorable dinner.", "rating": 5, "photo_url": None}
            for i, n in enumerate(("Asha", "Vikram", "Leela", "Omar"))
        ],
    )
    analysis = _analysis("Restaurant", "Hospitality", ["Families and diners"],
                         "Show the menu and encourage orders", ["Hospitable", "Classic"])
    return _state(ctx, analysis, _sections(ctx, ["testimonials", "about", "portfolio", "products"]))


def freelancer():
    ctx = _context(
        business_id=22,
        business_name="Tara Iyer",
        username="taraiyer",
        description="Independent UX writer helping product teams find their voice.",
        category="Freelancer",
        brand={"theme": "violet", "logo_url": None, "cover_url": IMG.format("tara-cover")},
        contact={"email": "tara@taraiyer.com", "phone": None, "address": None},
        social_links={"linkedin": "taraiyer"},
        services=[
            {"id": 200, "name": "UX Writing", "description": "Interface copy for apps.", "type": "service",
             "price": None, "currency": "INR", "image_url": None},
            {"id": 201, "name": "Voice Guidelines", "description": "Tone of voice documentation.", "type": "service",
             "price": None, "currency": "INR", "image_url": None},
        ],
        portfolio=[
            {"id": 210 + i, "title": t, "description": "Content design project.", "category": "UX",
             "image_url": IMG.format(f"tara-{i}"), "project_url": None}
            for i, t in enumerate(("Onboarding flow", "Checkout copy", "Help centre"))
        ],
        testimonials=[
            {"id": 220, "customer_name": "Priya N", "feedback": "Tara made our product sound human.", "rating": 5, "photo_url": None},
            {"id": 221, "customer_name": "Dev K", "feedback": "Clear, quick and thoughtful.", "rating": 5, "photo_url": None},
        ],
    )
    analysis = _analysis("Freelance UX writer", "Design", ["Product managers"],
                         "Introduce my story and attract work", ["Approachable", "Minimal", "Creative"])
    return _state(ctx, analysis, _sections(ctx, ["portfolio", "testimonials", "services", "about"]))


SCENARIOS = {
    "artisan_bakery": artisan_bakery,
    "luxury_photographer": luxury_photographer,
    "digital_agency": digital_agency,
    "restaurant": restaurant,
    "freelancer": freelancer,
}
