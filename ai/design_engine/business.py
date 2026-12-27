"""Read-only view of the trusted business context."""

from dataclasses import dataclass, field

from ai.design_engine.sanitize import (
    external_url,
    image_url,
    mailto_href,
    social_label,
    social_url,
    tel_href,
    text,
)


def unwrap_context(context: dict | None) -> dict:
    if not isinstance(context, dict):
        return {}
    inner = context.get("business_context")
    return inner if isinstance(inner, dict) else context


def records(context: dict, key: str) -> list[dict]:
    value = context.get(key)
    return [r for r in value if isinstance(r, dict)] if isinstance(value, list) else []


@dataclass
class Business:
    raw: dict
    name: str
    description: str
    category: str
    cover: str
    logo: str
    email: str
    phone: str
    address: str
    socials: list[dict]
    products: dict[str, dict]
    services: dict[str, dict]
    portfolio: dict[str, dict]
    testimonials: dict[str, dict]
    trusted_links: set[str] = field(default_factory=set)

    @classmethod
    def from_context(cls, context: dict | None) -> "Business":
        ctx = unwrap_context(context)
        brand = ctx.get("brand") if isinstance(ctx.get("brand"), dict) else {}
        contact = ctx.get("contact") if isinstance(ctx.get("contact"), dict) else {}
        raw_socials = ctx.get("social_links") if isinstance(ctx.get("social_links"), dict) else {}

        socials = []
        for platform, value in raw_socials.items():
            url = social_url(str(platform), value)
            if url:
                socials.append({"label": social_label(str(platform)), "href": url})

        def lookup(key: str) -> dict[str, dict]:
            return {str(r["id"]): r for r in records(ctx, key) if r.get("id") is not None}

        business = cls(
            raw=ctx,
            name=text(ctx.get("business_name")),
            description=text(ctx.get("description")),
            category=text(ctx.get("category")),
            cover=image_url(brand.get("cover_url")),
            logo=image_url(brand.get("logo_url")),
            email=text(contact.get("email")),
            phone=text(contact.get("phone")),
            address=text(contact.get("address")),
            socials=socials,
            products=lookup("products"),
            services=lookup("services"),
            portfolio=lookup("portfolio"),
            testimonials=lookup("testimonials"),
        )
        links = {s["href"] for s in socials}
        links |= {external_url(p.get("contact_url")) for p in business.products.values()}
        links |= {external_url(p.get("project_url")) for p in business.portfolio.values()}
        links |= {mailto_href(business.email), tel_href(business.phone)}
        business.trusted_links = {l for l in links if l}
        return business

    @property
    def has_contact(self) -> bool:
        return bool(self.email or self.phone or self.address)

    def image_pool(self) -> list[tuple[str, str]]:
        """Business-owned images in priority order as (url, alt)."""
        pool = [(self.cover, self.name)] if self.cover else []
        for source, key in ((self.portfolio, "title"), (self.products, "name"), (self.services, "name")):
            for record in source.values():
                url = image_url(record.get("image_url"))
                if url:
                    pool.append((url, text(record.get(key)) or self.name))
        seen: set[str] = set()
        unique = []
        for url, alt in pool:
            if url not in seen:
                seen.add(url)
                unique.append((url, alt))
        return unique

    def all_images(self) -> set[str]:
        images = {url for url, _ in self.image_pool()}
        images.add(self.logo)
        images |= {image_url(t.get("photo_url")) for t in self.testimonials.values()}
        images.discard("")
        return images
