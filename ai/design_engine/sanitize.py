"""Value cleanup and URL rules shared by the converter and validator."""

import math
import re
from decimal import Decimal, InvalidOperation
from typing import Any
from urllib.parse import urlsplit

ANCHOR_RE = re.compile(r"^[a-z][a-z0-9-]*$")
HEX_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
EMAIL_RE = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
PHONE_RE = re.compile(r"^\+?[0-9]{6,20}$")
DOMAIN_RE = re.compile(r"^(?:[a-z0-9-]+\.)+[a-z]{2,}(?:[/:?#].*)?$", re.IGNORECASE)
HANDLE_RE = re.compile(r"^@?[A-Za-z0-9._-]{1,60}$")

SOCIAL_BASES = {
    "instagram": "https://www.instagram.com/{}",
    "linkedin": "https://www.linkedin.com/in/{}",
    "youtube": "https://www.youtube.com/@{}",
    "facebook": "https://www.facebook.com/{}",
    "twitter": "https://x.com/{}",
    "x": "https://x.com/{}",
    "tiktok": "https://www.tiktok.com/@{}",
    "pinterest": "https://www.pinterest.com/{}",
    "behance": "https://www.behance.net/{}",
    "dribbble": "https://dribbble.com/{}",
    "github": "https://github.com/{}",
}

SOCIAL_LABELS = {
    "linkedin": "LinkedIn",
    "youtube": "YouTube",
    "tiktok": "TikTok",
    "github": "GitHub",
    "x": "X",
    "whatsapp": "WhatsApp",
}

CURRENCY_SYMBOLS = {
    "INR": "₹",
    "USD": "$",
    "GBP": "£",
    "EUR": "€",
    "AED": "AED ",
    "SGD": "S$",
    "LKR": "Rs ",
}


def text(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


def is_http_url(value: Any) -> bool:
    if not isinstance(value, str) or not value or any(c.isspace() or ord(c) < 32 for c in value):
        return False
    if not re.match(r"^https?://", value, re.IGNORECASE):
        return False
    try:
        parts = urlsplit(value)
        host = parts.hostname
        _ = parts.port
    except ValueError:
        return False
    return bool(host) and ("." in host or host == "localhost") and not parts.username and not parts.password


def image_url(value: Any) -> str:
    candidate = text(value)
    return candidate if is_http_url(candidate) else ""


def external_url(value: Any) -> str:
    """Normalise a stored business link into an absolute http(s) URL."""
    candidate = text(value)
    if not candidate:
        return ""
    if is_http_url(candidate):
        return candidate
    if DOMAIN_RE.match(candidate) and is_http_url(f"https://{candidate}"):
        return f"https://{candidate}"
    return ""


def social_url(platform: str, value: Any) -> str:
    candidate = text(value)
    if not candidate:
        return ""
    key = platform.strip().lower()
    looks_like_url = (
        re.match(r"^(https?://|www\.)", candidate, re.IGNORECASE)
        or "/" in candidate
        or re.match(rf"^{re.escape(key)}\.[a-z]{{2,}}$", candidate, re.IGNORECASE)
        or key not in SOCIAL_BASES
    )
    if looks_like_url:
        url = external_url(candidate)
        if url:
            return url
    if key == "whatsapp":
        digits = re.sub(r"\D", "", candidate)
        return f"https://wa.me/{digits}" if 7 <= len(digits) <= 15 else ""
    base = SOCIAL_BASES.get(key)
    if base and HANDLE_RE.match(candidate):
        return base.format(candidate.lstrip("@"))
    return ""


def social_label(platform: str) -> str:
    key = platform.strip().lower()
    return SOCIAL_LABELS.get(key) or key.replace("_", " ").replace("-", " ").title() or "Website"


def tel_href(phone: str) -> str:
    digits = re.sub(r"[^\d+]", "", phone)
    return f"tel:{digits}" if PHONE_RE.match(digits) else ""


def mailto_href(email: str) -> str:
    return f"mailto:{email}" if EMAIL_RE.match(email) else ""


def href_kind(href: Any) -> str | None:
    """Classify an allowed link target, or return None when it is unsafe."""
    if not isinstance(href, str) or not href:
        return None
    if href.startswith("#"):
        return "anchor" if ANCHOR_RE.match(href[1:]) else None
    if href.startswith("mailto:"):
        return "mailto" if EMAIL_RE.match(href[7:]) else None
    if href.startswith("tel:"):
        return "tel" if PHONE_RE.match(href[4:]) else None
    return "external" if is_http_url(href) else None


def format_price(price: Any, currency: Any) -> str:
    if price is None or isinstance(price, bool):
        return ""
    if isinstance(price, float) and not math.isfinite(price):
        return ""
    try:
        amount = Decimal(str(price))
    except (InvalidOperation, ValueError):
        return ""
    if not amount.is_finite() or amount < 0:
        return ""
    try:
        amount = amount.quantize(Decimal("0.01"))
    except InvalidOperation:
        return ""
    number = f"{amount:,.0f}" if amount == amount.to_integral_value() else f"{amount:,.2f}"
    code = text(currency).upper()
    if not code:
        return number
    return f"{CURRENCY_SYMBOLS.get(code, code + ' ')}{number}"


def link(label: str = "", href: str = "") -> dict:
    return {"label": label, "href": href} if label and href else {"label": "", "href": ""}
