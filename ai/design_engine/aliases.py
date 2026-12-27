"""Maps free-form LangGraph section types onto canonical section kinds."""

import re

# Canonical kind -> Studio component.
KIND_COMPONENTS = {
    "navbar": "Navbar",
    "hero": "Hero",
    "products": "ProductGrid",
    "services": "ProductGrid",
    "about": "BrandStory",
    "portfolio": "ImageGallery",
    "testimonials": "Testimonials",
    "contact": "ContactSection",
    "footer": "Footer",
}

# Components a section kind may be rendered with. The first is the default.
KIND_ALTERNATIVES = {
    **{kind: (component,) for kind, component in KIND_COMPONENTS.items()},
    "services": ("ProductGrid", "BrandStory"),
    "portfolio": ("ImageGallery", "ProductGrid"),
}

KIND_ANCHORS = {
    "navbar": "top",
    "hero": "home",
    "products": "products",
    "services": "services",
    "about": "about",
    "portfolio": "portfolio",
    "testimonials": "reviews",
    "contact": "contact",
    "footer": "footer",
}

KIND_LABELS = {
    "hero": "Home",
    "products": "Products",
    "services": "Services",
    "about": "About",
    "portfolio": "Portfolio",
    "testimonials": "Reviews",
    "contact": "Contact",
}

_ALIASES = {
    "navbar": ["navbar", "nav", "navigation", "header", "site_header", "menu_bar"],
    "hero": ["hero", "hero_section", "hero_banner", "banner", "intro", "introduction", "masthead", "landing"],
    "products": [
        "products", "product", "product_catalog", "product_catalogue", "featured_products",
        "product_grid", "product_list", "catalog", "catalogue", "shop", "store", "menu", "our_products",
    ],
    "services": [
        "services", "service", "service_catalog", "service_catalogue", "featured_services",
        "service_list", "our_services", "what_we_do", "offerings",
    ],
    "about": ["about", "about_us", "about_me", "story", "our_story", "brand_story", "who_we_are", "bio"],
    "portfolio": [
        "portfolio", "portfolio_projects", "projects", "project", "gallery", "image_gallery",
        "work", "our_work", "showcase", "case_studies",
    ],
    "testimonials": [
        "testimonials", "testimonial", "reviews", "review", "customer_reviews", "client_reviews",
        "feedback", "social_proof",
    ],
    "contact": [
        "contact", "contact_us", "contact_section", "contact_info", "contact_information", "contact_details",
        "contact_form", "get_in_touch", "enquiry", "inquiry", "location",
    ],
    "footer": ["footer", "site_footer"],
}

SECTION_ALIASES = {alias: kind for kind, aliases in _ALIASES.items() for alias in aliases}


def normalize_type(value: object) -> str:
    if not isinstance(value, str):
        return ""
    spaced = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", value.strip())
    return re.sub(r"[^a-z0-9]+", "_", spaced.lower()).strip("_")


def resolve_kind(value: object) -> str | None:
    key = normalize_type(value)
    if key in SECTION_ALIASES:
        return SECTION_ALIASES[key]
    if key.endswith("_section"):
        return SECTION_ALIASES.get(key[: -len("_section")])
    return None


def resolve_component(value: object) -> str | None:
    kind = resolve_kind(value)
    return KIND_COMPONENTS[kind] if kind else None
