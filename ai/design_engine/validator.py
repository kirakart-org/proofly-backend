"""Server-side validation of StudioData against the component contract."""

import math
from dataclasses import dataclass, field

from ai.design_engine.business import Business
from ai.design_engine.contract import component_names, get_component, load_contract, variant_ids
from ai.design_engine.issues import Issue, IssueLog
from ai.design_engine.sanitize import ANCHOR_RE, HEX_RE, format_price, href_kind, image_url, is_http_url, text


@dataclass
class ValidationReport:
    errors: list[Issue] = field(default_factory=list)
    warnings: list[Issue] = field(default_factory=list)

    @property
    def is_valid(self) -> bool:
        return not self.errors

    def codes(self) -> list[str]:
        return [issue.code for issue in self.errors]

    def to_dict(self) -> dict:
        return {
            "is_valid": self.is_valid,
            "errors": [e.to_dict() for e in self.errors],
            "warnings": [w.to_dict() for w in self.warnings],
        }


class _Validator:
    def __init__(self, business: Business | None):
        self.log = IssueLog()
        self.business = business
        self.contract = load_contract()
        self.anchor_links: list[tuple[str, str]] = []

    def run(self, data: object) -> ValidationReport:
        log = self.log
        if not isinstance(data, dict):
            log.error("invalid_document", "$", "StudioData must be an object.")
            return self.report()

        self.exact_keys(data, ("root", "content", "zones"), "$")
        if "root" in data:
            self.root(data["root"])
        if "zones" in data and data["zones"] != {}:
            log.error("invalid_zones", "zones", "zones must be an empty object.")

        content = data.get("content")
        if not isinstance(content, list):
            if "content" in data:
                log.error("invalid_type", "content", "content must be an array.")
            return self.report()
        if not content:
            log.error("empty_document", "content", "StudioData must contain sections.")
            return self.report()

        sections: list[tuple[int, str, dict]] = []
        for index, section in enumerate(content):
            parsed = self.section(section, f"content[{index}]")
            if parsed:
                sections.append((index, *parsed))

        self.ordering(sections, len(content))
        self.uniqueness(sections)
        anchors = {props.get("anchor") for _, _, props in sections if isinstance(props.get("anchor"), str)}
        for path, target in self.anchor_links:
            if target not in anchors:
                log.error("broken_anchor", path, f"Link target #{target} does not match any section anchor.")

        for index, name, props in sections:
            self.business_data(name, props, f"content[{index}].props")
        return self.report()

    def report(self) -> ValidationReport:
        return ValidationReport(self.log.errors, self.log.warnings)

    def exact_keys(self, value: dict, keys, path: str) -> None:
        for key in keys:
            if key not in value:
                self.log.error("missing_property", f"{path}.{key}", f"Missing property {key!r}.")
        for key in value:
            if key not in keys:
                self.log.error("unknown_property", f"{path}.{key}", f"Unknown property {key!r}.")

    def root(self, root: object) -> None:
        if not isinstance(root, dict):
            self.log.error("invalid_type", "root", "root must be an object.")
            return
        self.exact_keys(root, ("props",), "root")
        props = root.get("props")
        if not isinstance(props, dict):
            if "props" in root:
                self.log.error("invalid_type", "root.props", "root.props must be an object.")
            return
        specs = self.contract["root"]["properties"]
        self.exact_keys(props, specs, "root.props")
        theme = self.contract["theme"]
        for key, spec in specs.items():
            if key not in props:
                continue
            path, value = f"root.props.{key}", props[key]
            token = theme.get(key)
            if token is None:
                self.value(value, spec, path)
            elif "options" in token:
                if value not in token["options"]:
                    self.log.error("invalid_theme_token", path, f"{value!r} is not a valid {key}. Allowed: {', '.join(token['options'])}.")
            elif token.get("format") == "color":
                if value != "" and not (isinstance(value, str) and HEX_RE.match(value)):
                    self.log.error("invalid_theme_token", path, f"{value!r} is not a #RRGGBB colour.")

    def section(self, section: object, path: str) -> tuple[str, dict] | None:
        log = self.log
        if not isinstance(section, dict):
            log.error("invalid_type", path, "Section must be an object.")
            return None
        self.exact_keys(section, ("type", "props"), path)
        name = section.get("type")
        component = get_component(name) if isinstance(name, str) else None
        if component is None:
            log.error("unknown_component", f"{path}.type", f"Unknown component {name!r}. Registered: {', '.join(component_names())}.")
            return None
        props = section.get("props")
        if not isinstance(props, dict):
            if "props" in section:
                log.error("invalid_type", f"{path}.props", "props must be an object.")
            return None

        specs = component["properties"]
        base = f"{path}.props"
        self.exact_keys(props, specs, base)
        for key, spec in specs.items():
            if key not in props:
                continue
            value = props[key]
            if key == "variant":
                allowed = variant_ids(name)
                if value not in allowed:
                    legacy = component["legacyVariants"].get(value) if isinstance(value, str) else None
                    hint = f" Did you mean {legacy!r}?" if legacy else ""
                    log.error("invalid_variant", f"{base}.variant", f"{value!r} is not a {name} variant. Allowed: {', '.join(allowed)}.{hint}")
                continue
            if key in ("tone", "spacing"):
                allowed = self.contract["sectionBase"][key]
                if value not in allowed:
                    log.error("invalid_theme_token", f"{base}.{key}", f"{value!r} is not a valid {key}. Allowed: {', '.join(allowed)}.")
                continue
            self.value(value, spec, f"{base}.{key}")
        return name, props

    def value(self, value: object, spec: dict, path: str) -> None:
        log = self.log
        kind = spec["type"]
        required = spec.get("required", False)

        if kind == "string":
            if not isinstance(value, str):
                log.error("invalid_type", path, f"Expected a string, got {type(value).__name__}.")
                return
            if required and not value.strip():
                log.error("required_property", path, "A non-empty value is required.")
                return
            fmt = spec.get("format")
            if fmt == "image" and value:
                if not is_http_url(value):
                    log.error("invalid_image_url", path, f"{value!r} is not a valid http(s) image URL.")
                elif self.business and value not in self.business.all_images():
                    log.error("unverified_image", path, f"Image {value!r} does not belong to this business.")
            elif fmt == "anchor" and not ANCHOR_RE.match(value):
                log.error("invalid_anchor", path, f"{value!r} is not a valid anchor ID.")
            elif fmt == "color" and value and not HEX_RE.match(value):
                log.error("invalid_color", path, f"{value!r} is not a #RRGGBB colour.")
            elif fmt == "id" and any(c.isspace() for c in value):
                log.error("invalid_id", path, "Section IDs cannot contain whitespace.")
        elif kind == "enum":
            if value not in spec["options"]:
                log.error("invalid_option", path, f"{value!r} is not allowed. Allowed: {', '.join(spec['options'])}.")
        elif kind == "boolean":
            if not isinstance(value, bool):
                log.error("invalid_type", path, f"Expected a boolean, got {type(value).__name__}.")
        elif kind == "number":
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
                log.error("invalid_type", path, f"Expected a number, got {type(value).__name__}.")
            elif ("min" in spec and value < spec["min"]) or ("max" in spec and value > spec["max"]):
                log.error("out_of_range", path, f"{value} is outside {spec.get('min')}..{spec.get('max')}.")
        elif kind == "object":
            if not isinstance(value, dict):
                log.error("invalid_type", path, f"Expected an object, got {type(value).__name__}.")
                return
            props = spec["properties"]
            self.exact_keys(value, props, path)
            for key, child in props.items():
                if key in value:
                    self.value(value[key], child, f"{path}.{key}")
            if spec.get("format") == "link" or set(props) == {"label", "href"}:
                self.link(value, path)
        elif kind == "array":
            if not isinstance(value, list):
                log.error("invalid_type", path, f"Expected an array, got {type(value).__name__}.")
                return
            if required and not value:
                log.error("required_property", path, "At least one item is required.")
            if "maxItems" in spec and len(value) > spec["maxItems"]:
                log.error("too_many_items", path, f"At most {spec['maxItems']} items are allowed.")
            for index, item in enumerate(value):
                self.value(item, spec["items"], f"{path}[{index}]")

    def link(self, value: dict, path: str) -> None:
        label, href = value.get("label"), value.get("href")
        if not isinstance(label, str) or not isinstance(href, str):
            return
        if not label.strip() and not href:
            return
        if not label.strip():
            self.log.error("invalid_link", f"{path}.label", "A link with a target needs a label.")
        if not href:
            self.log.error("invalid_link", f"{path}.href", "A link with a label needs a target.")
            return
        kind = href_kind(href)
        if kind is None:
            self.log.error("invalid_link", f"{path}.href", f"{href!r} is not an allowed link. Use #anchor, http(s), mailto: or tel:.")
        elif kind == "anchor":
            self.anchor_links.append((f"{path}.href", href[1:]))
        elif self.business and href not in self.business.trusted_links:
            self.log.error("unverified_link", f"{path}.href", f"Link {href!r} does not belong to this business.")

    def ordering(self, sections: list[tuple[int, str, dict]], total: int) -> None:
        log = self.log
        names = [name for _, name, _ in sections]
        for required in ("Navbar", "Hero", "Footer"):
            count = names.count(required)
            if count == 0:
                log.error("invalid_order", "content", f"A {required} section is required.")
            elif count > 1:
                log.error("invalid_order", "content", f"Only one {required} section is allowed.")
        if names.count("ContactSection") > 1:
            log.error("invalid_order", "content", "Only one ContactSection is allowed.")

        expected = {"Navbar": 0, "Hero": 1, "Footer": total - 1, "ContactSection": total - 2}
        for index, name, _ in sections:
            if name in expected and index != expected[name]:
                log.error("invalid_order", f"content[{index}]", f"{name} must be at position {expected[name]}.")

    def uniqueness(self, sections: list[tuple[int, str, dict]]) -> None:
        for key in ("id", "anchor"):
            seen: set[str] = set()
            for index, _, props in sections:
                value = props.get(key)
                if not isinstance(value, str) or not value:
                    continue
                if value in seen:
                    self.log.error(f"duplicate_{key}", f"content[{index}].props.{key}", f"Duplicate {key} {value!r}.")
                seen.add(value)

    def business_data(self, name: str, props: dict, path: str) -> None:
        log, b = self.log, self.business
        if name == "ContactSection":
            fields = ("email", "phone", "address", "hours")
            has_details = any(text(props.get(f)) for f in fields)
            if not has_details and props.get("showForm") is not True:
                log.error(
                    "missing_business_data",
                    path,
                    "ContactSection needs at least one contact detail or an enabled enquiry form.",
                )
        if b is None:
            return

        if name in ("Navbar", "Footer") and props.get("brand") != b.name:
            log.error("business_mismatch", f"{path}.brand", f"Brand must be the business name {b.name!r}.")
        if name == "ContactSection":
            for key in ("email", "phone", "address"):
                value = text(props.get(key))
                if value and value != getattr(b, key):
                    log.error("unverified_contact", f"{path}.{key}", f"{key} does not match the business record.")
            if text(props.get("hours")):
                log.error("unverified_contact", f"{path}.hours", "Opening hours are not stored for this business.")
        if name == "ProductGrid":
            known = {
                (text(r.get("name")), format_price(r.get("price"), r.get("currency")), image_url(r.get("image_url")))
                for source in (b.products, b.services)
                for r in source.values()
            }
            if props.get("anchor") == "portfolio":
                known |= {(text(r.get("title")), "", image_url(r.get("image_url"))) for r in b.portfolio.values()}
            for i, item in enumerate(_items(props, "products")):
                key = (text(item.get("name")), text(item.get("price")), text(item.get("image")))
                if key not in known:
                    log.error("unverified_item", f"{path}.products[{i}]", f"{key[0]!r} does not match a business product or service.")
        if name == "Testimonials":
            known = {(text(r.get("customer_name")), text(r.get("feedback"))) for r in b.testimonials.values()}
            for i, item in enumerate(_items(props, "testimonials")):
                if (text(item.get("name")), text(item.get("quote"))) not in known:
                    log.error("unverified_item", f"{path}.testimonials[{i}]", "Testimonial does not match a business record.")
        if name == "ImageGallery":
            known = {image_url(r.get("image_url")) for r in b.portfolio.values()} - {""}
            for i, item in enumerate(_items(props, "images")):
                if text(item.get("image")) not in known:
                    log.error("unverified_item", f"{path}.images[{i}]", "Gallery image does not match a business portfolio project.")


def _items(props: dict, key: str) -> list[dict]:
    value = props.get(key)
    return [v if isinstance(v, dict) else {} for v in value] if isinstance(value, list) else []


def validate_studio_data(data: object, business_context: dict | None = None) -> ValidationReport:
    """Validate StudioData. With a business context, facts are checked against it too."""
    business = None
    if business_context is not None:
        business = Business.from_context(business_context)
        if not business.name:
            issue = Issue("missing_business_data", "business_context.business_name", "Business name is required.")
            return ValidationReport(errors=[issue])
    return _Validator(business).run(data)
