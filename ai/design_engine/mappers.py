"""Per-section mappers from validated LangGraph content to Studio props.

Copy may come from the generated section. Facts (records, prices, images,
contact details) always come from the trusted business context.
"""

from dataclasses import dataclass, field

from ai.design_engine.aliases import KIND_ANCHORS, KIND_COMPONENTS, KIND_LABELS
from ai.design_engine.business import Business
from ai.design_engine.contract import empty_item, empty_props
from ai.design_engine.issues import IssueLog
from ai.design_engine.sanitize import external_url, format_price, image_url, text


@dataclass
class MappedSection:
    kind: str
    props: dict
    source: dict
    path: str
    component_override: str = ""

    @property
    def component(self) -> str:
        return self.component_override or KIND_COMPONENTS[self.kind]


@dataclass
class MappingContext:
    business: Business
    log: IssueLog
    unmapped_links: list[dict] = field(default_factory=list)
    _used_images: set[str] = field(default_factory=set)

    def take_image(self, allow_reuse: bool = False) -> tuple[str, str]:
        pool = self.business.image_pool()
        for url, alt in pool:
            if url not in self._used_images:
                self._used_images.add(url)
                return url, alt
        if allow_reuse and pool:
            return pool[0]
        return "", ""


def new_props(kind: str, component: str = "") -> dict:
    props = empty_props(component or KIND_COMPONENTS[kind])
    props["anchor"] = KIND_ANCHORS[kind]
    return props


def _copy(section: dict, key: str, *fallbacks: str) -> str:
    value = text(section.get(key))
    if value:
        return value
    extra = section.get("content") if isinstance(section.get("content"), dict) else {}
    for name in fallbacks:
        value = text(extra.get(name))
        if value:
            return value
    return ""


def _heading(section: dict, props: dict, fallback: str) -> None:
    props["eyebrow"] = _copy(section, "eyebrow", "eyebrow")
    props["title"] = _copy(section, "headline", "headline", "title", "heading") or fallback
    if "description" in props:
        props["description"] = _copy(section, "description", "description", "subtitle")


def _trusted_items(section: dict, lookup: dict[str, dict], ctx: MappingContext, path: str, label: str) -> list[dict]:
    items = section.get("items") if isinstance(section.get("items"), list) else []
    found: list[dict] = []
    seen: set[str] = set()
    for index, item in enumerate(items):
        item_id = item.get("id") if isinstance(item, dict) else None
        key = str(item_id) if item_id is not None else ""
        record = lookup.get(key)
        if record is None:
            ctx.log.warn("unverified_item", f"{path}.items[{index}]", f"Dropped {label} item {item_id!r}: no matching business record.")
            continue
        if key in seen:
            continue
        seen.add(key)
        found.append(record)
    return found


def _image(record: dict, key: str, ctx: MappingContext, path: str) -> str:
    raw = text(record.get(key))
    url = image_url(raw)
    if raw and not url:
        ctx.log.warn("invalid_image_url", path, f"Ignored unsupported image URL {raw!r}.")
    return url


def _keep_unmapped(ctx: MappingContext, kind: str, record: dict, key: str, path: str) -> None:
    raw = text(record.get(key))
    if not raw:
        return
    url = external_url(raw)
    if not url:
        ctx.log.warn("invalid_link", path, f"Ignored unsupported link {raw!r}.")
        return
    ctx.unmapped_links.append({"kind": kind, "id": record.get("id"), "field": key, "url": url})
    ctx.log.warn("unmapped_link", path, f"{KIND_COMPONENTS[kind]} has no per-item link field; {url} is reported in unmapped_links.")


def map_hero(section: dict, ctx: MappingContext, path: str) -> dict:
    b = ctx.business
    props = new_props("hero")
    props["eyebrow"] = _copy(section, "eyebrow", "eyebrow") or b.category
    props["title"] = _copy(section, "headline", "headline", "title", "heading") or b.name
    props["description"] = _copy(section, "description", "description", "subtitle") or b.description
    extra = section.get("content") if isinstance(section.get("content"), dict) else {}
    requested = image_url(extra.get("image_url") or extra.get("cover_url") or extra.get("image"))
    owned = dict(b.image_pool())
    if requested and requested in owned:
        ctx._used_images.add(requested)
        image, alt = requested, owned[requested]
    else:
        if requested:
            ctx.log.warn("unverified_image", f"{path}.content", "Ignored hero image that is not owned by the business.")
        image, alt = ctx.take_image()
    props["image"] = image
    props["imageAlt"] = alt if image else ""
    if not image:
        ctx.log.warn("missing_image", f"{path}.image", "No business image is available for the hero.")
    return props


def _map_offerings(kind: str, section: dict, ctx: MappingContext, path: str) -> dict | None:
    lookup = ctx.business.products if kind == "products" else ctx.business.services
    label = "product" if kind == "products" else "service"
    props = new_props(kind)
    _heading(section, props, KIND_LABELS[kind])
    for record in _trusted_items(section, lookup, ctx, path, label):
        name = text(record.get("name"))
        item_path = f"{path}.items[id={record.get('id')}]"
        if not name:
            ctx.log.warn("missing_business_data", item_path, f"Dropped {label} without a name.")
            continue
        item = empty_item("ProductGrid", "products")
        tag = text(record.get("category"))
        if kind == "services":
            service_type = text(record.get("type"))
            tag = "" if service_type.lower() in ("", "service") else service_type.replace("_", " ").capitalize()
        item.update(
            name=name,
            description=text(record.get("description")),
            price=format_price(record.get("price"), record.get("currency")),
            tag=tag,
            image=_image(record, "image_url", ctx, item_path),
        )
        if kind == "products":
            _keep_unmapped(ctx, kind, record, "contact_url", item_path)
        props["products"].append(item)
    if not props["products"]:
        ctx.log.warn("empty_section", path, f"Omitted {kind} section: no verified {kind} are available.")
        return None
    return props


def map_products(section: dict, ctx: MappingContext, path: str) -> dict | None:
    return _map_offerings("products", section, ctx, path)


def map_services(section: dict, ctx: MappingContext, path: str) -> dict | None:
    return _map_offerings("services", section, ctx, path)


def map_portfolio(section: dict, ctx: MappingContext, path: str) -> dict | None:
    props = new_props("portfolio")
    _heading(section, props, KIND_LABELS["portfolio"])
    props["showCaptions"] = True
    for record in _trusted_items(section, ctx.business.portfolio, ctx, path, "portfolio"):
        item_path = f"{path}.items[id={record.get('id')}]"
        image = _image(record, "image_url", ctx, item_path)
        if not image:
            ctx.log.warn("missing_image", item_path, f"Skipped portfolio project {text(record.get('title'))!r}: it has no image.")
            continue
        item = empty_item("ImageGallery", "images")
        item.update(image=image, caption=text(record.get("title")))
        _keep_unmapped(ctx, "portfolio", record, "project_url", item_path)
        props["images"].append(item)
    if not props["images"]:
        ctx.log.warn("empty_section", path, "Omitted portfolio section: no portfolio images are available.")
        return None
    return props


def map_testimonials(section: dict, ctx: MappingContext, path: str) -> dict | None:
    props = new_props("testimonials")
    _heading(section, props, KIND_LABELS["testimonials"])
    for record in _trusted_items(section, ctx.business.testimonials, ctx, path, "testimonial"):
        item_path = f"{path}.items[id={record.get('id')}]"
        quote, name = text(record.get("feedback")), text(record.get("customer_name"))
        if not quote or not name:
            ctx.log.warn("missing_business_data", item_path, "Dropped testimonial without a name or feedback.")
            continue
        rating = record.get("rating")
        rating = max(0, min(5, int(rating))) if isinstance(rating, (int, float)) and not isinstance(rating, bool) else 0
        item = empty_item("Testimonials", "testimonials")
        item.update(quote=quote, name=name, role="", avatar=_image(record, "photo_url", ctx, item_path), rating=rating)
        props["testimonials"].append(item)
    if not props["testimonials"]:
        ctx.log.warn("empty_section", path, "Omitted testimonials section: no verified testimonials are available.")
        return None
    return props


def map_about(section: dict, ctx: MappingContext, path: str) -> dict | None:
    body = _copy(section, "description", "description", "body", "text") or ctx.business.description
    if not body:
        ctx.log.warn("empty_section", path, "Omitted about section: no business description is available.")
        return None
    props = new_props("about")
    _heading(section, props, f"About {ctx.business.name}")
    props["body"] = body
    props["image"], _ = ctx.take_image(allow_reuse=True)
    props["secondaryImage"], _ = ctx.take_image()
    if not props["image"]:
        ctx.log.warn("missing_image", f"{path}.image", "No business image is available for the about section.")
    return props


def map_contact(section: dict, ctx: MappingContext, path: str) -> dict | None:
    b = ctx.business
    for key in ("email", "phone", "address"):
        if not getattr(b, key):
            ctx.log.warn("missing_contact", f"{path}.{key}", f"Business {key} is not available.")
    if not b.has_contact:
        ctx.log.warn(
            "missing_contact",
            path,
            "Generated a form-only contact section because the business has no email, phone or address.",
        )
    props = new_props("contact")
    _heading(section, props, "Contact")
    props.update(
        address=b.address,
        phone=b.phone,
        email=b.email,
        hours="",
        showForm=True,
        submitLabel="Send Enquiry",
    )
    props["image"], _ = ctx.take_image()
    return props


def map_services_as_story(section: dict, ctx: MappingContext, path: str) -> dict | None:
    """Render a short list of services as BrandStory values."""
    records = [r for r in _trusted_items(section, ctx.business.services, ctx, path, "service") if text(r.get("name"))]
    if not records:
        ctx.log.warn("empty_section", path, "Omitted services section: no verified services are available.")
        return None
    body = _copy(section, "description", "description", "subtitle") or ctx.business.description
    if not body or len(records) > 6:
        ctx.log.warn("component_adjusted", path, "Rendered services as ProductGrid because BrandStory cannot hold them.")
        return None
    props = new_props("services", "BrandStory")
    _heading(section, props, KIND_LABELS["services"])
    props["body"] = body
    for record in records:
        price = format_price(record.get("price"), record.get("currency"))
        description = " · ".join(part for part in (text(record.get("description")), price) if part)
        item = empty_item("BrandStory", "values")
        item.update(title=text(record.get("name")), description=description)
        props["values"].append(item)
    owned = [url for url in (image_url(r.get("image_url")) for r in records) if url]
    pool = ctx.business.image_pool()
    props["image"] = owned[0] if owned else (pool[-1][0] if pool else "")
    props["secondaryImage"] = owned[1] if len(owned) > 1 else ""
    return props


def map_portfolio_as_grid(section: dict, ctx: MappingContext, path: str) -> dict | None:
    """Render portfolio projects as ProductGrid cards with their descriptions."""
    props = new_props("portfolio", "ProductGrid")
    _heading(section, props, KIND_LABELS["portfolio"])
    for record in _trusted_items(section, ctx.business.portfolio, ctx, path, "portfolio"):
        item_path = f"{path}.items[id={record.get('id')}]"
        title = text(record.get("title"))
        image = _image(record, "image_url", ctx, item_path)
        if not title or not image:
            ctx.log.warn("missing_image", item_path, f"Skipped portfolio project {title!r}: it needs a title and an image.")
            continue
        item = empty_item("ProductGrid", "products")
        item.update(name=title, description=text(record.get("description")), price="", tag=text(record.get("category")), image=image)
        _keep_unmapped(ctx, "portfolio", record, "project_url", item_path)
        props["products"].append(item)
    if not props["products"]:
        ctx.log.warn("empty_section", path, "Omitted portfolio section: no portfolio images are available.")
        return None
    return props


ALTERNATE_MAPPERS = {
    ("services", "BrandStory"): map_services_as_story,
    ("portfolio", "ProductGrid"): map_portfolio_as_grid,
}

MAPPERS = {
    "hero": map_hero,
    "products": map_products,
    "services": map_services,
    "about": map_about,
    "portfolio": map_portfolio,
    "testimonials": map_testimonials,
    "contact": map_contact,
}
