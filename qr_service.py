"""Stable business QR destinations, safe public redirects, and QR image generation."""

from __future__ import annotations

import os
import re
import secrets
import struct
import zlib
from urllib.parse import urlparse

import segno
from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from models import Business
from subscription_service import get_entitlement, require_subscription_access

PUBLIC_APP_ORIGIN = os.getenv("PUBLIC_APP_ORIGIN", "https://prooflynk.app").rstrip("/")
PUBLIC_SITE_DOMAIN = os.getenv("PUBLIC_SITE_DOMAIN", "prooflynk.app").strip().lower()
QR_IDENTIFIER_PATTERN = re.compile(r"^[a-f0-9]{16}$")
USERNAME_PATTERN = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,78}[a-z0-9])?$")
PRINT_MIN_PIXELS = 1024
QUIET_ZONE_MODULES = 4
BRANDED_LOGO_MODULES = 5


def qr_capabilities(plan_code: str | None, has_access: bool) -> dict:
    paid = bool(has_access and plan_code in {"pro", "business"})
    return {
        "png": True,
        "svg": paid,
        "branded": paid,
        "plan": plan_code or "free_trial",
    }


def public_website_url(username: str) -> str:
    normalized = (username or "").strip().lower()
    if not USERNAME_PATTERN.fullmatch(normalized):
        raise HTTPException(status_code=404, detail="This website is not available")
    return f"https://{normalized}.{PUBLIC_SITE_DOMAIN}"


def qr_scan_url(identifier: str) -> str:
    return f"{PUBLIC_APP_ORIGIN}/qr/{identifier}"


def is_safe_redirect_url(url: str) -> bool:
    parsed = urlparse(url)
    if parsed.scheme != "https" or parsed.username or parsed.password or parsed.port:
        return False
    if parsed.path not in {"", "/"} or parsed.query or parsed.fragment:
        return False
    host = (parsed.hostname or "").lower()
    suffix = f".{PUBLIC_SITE_DOMAIN}"
    if not host.endswith(suffix):
        return False
    username = host[: -len(suffix)]
    return bool(USERNAME_PATTERN.fullmatch(username)) and public_website_url(username) == url.rstrip("/")


def ensure_qr_identifier(db: Session, business: Business) -> str:
    if business.qr_identifier and QR_IDENTIFIER_PATTERN.fullmatch(business.qr_identifier):
        return business.qr_identifier

    for _ in range(8):
        identifier = secrets.token_hex(8)
        business.qr_identifier = identifier
        try:
            db.commit()
            db.refresh(business)
            return identifier
        except IntegrityError:
            db.rollback()
            db.refresh(business)
            if business.qr_identifier and QR_IDENTIFIER_PATTERN.fullmatch(business.qr_identifier):
                return business.qr_identifier

    raise HTTPException(status_code=500, detail="Unable to create a QR destination.")


def owned_business_or_404(db: Session, business_id: int, user_id: int) -> Business:
    business = (
        db.query(Business)
        .filter(Business.id == business_id, Business.user_id == user_id)
        .first()
    )
    if not business:
        raise HTTPException(status_code=404, detail="Business not found")
    return business


def qr_payload(db: Session, business: Business, user_id: int) -> dict:
    identifier = ensure_qr_identifier(db, business)
    entitlement = get_entitlement(db, user_id)
    capabilities = qr_capabilities(entitlement.get("plan"), bool(entitlement.get("has_access")))
    website_url = ""
    try:
        website_url = public_website_url(business.username)
    except HTTPException:
        website_url = ""
    return {
        "business_id": business.id,
        "business_name": business.name,
        "username": business.username,
        "is_published": bool(business.is_published),
        "website_url": website_url,
        "qr_identifier": identifier,
        "qr_url": qr_scan_url(identifier),
        "capabilities": capabilities,
    }


def resolve_qr_destination(db: Session, identifier: str) -> str:
    if not QR_IDENTIFIER_PATTERN.fullmatch(identifier or ""):
        raise HTTPException(status_code=404, detail="QR code not found")

    business = db.query(Business).filter(Business.qr_identifier == identifier).first()
    if not business:
        raise HTTPException(status_code=404, detail="QR code not found")
    if not business.is_published:
        raise HTTPException(status_code=404, detail="This website is not available")

    require_subscription_access(db=db, user_id=business.user_id)
    destination = public_website_url(business.username)
    if not is_safe_redirect_url(destination):
        raise HTTPException(status_code=404, detail="This website is not available")
    return destination


def require_qr_style(capabilities: dict, image_format: str, style: str) -> str:
    normalized_style = (style or "plain").strip().lower()
    if normalized_style not in {"plain", "branded"}:
        raise HTTPException(status_code=422, detail="QR style must be plain or branded.")
    if image_format == "svg" and not capabilities["svg"]:
        raise HTTPException(
            status_code=403,
            detail={"code": "PLAN_UPGRADE_REQUIRED", "message": "SVG downloads are available on Pro and Business."},
        )
    if normalized_style == "branded" and not capabilities["branded"]:
        raise HTTPException(
            status_code=403,
            detail={"code": "PLAN_UPGRADE_REQUIRED", "message": "Branded QR codes are available on Pro and Business."},
        )
    return normalized_style


def _qr_matrix(url: str):
    qr = segno.make(url, error="h", boost_error=False)
    return qr.matrix


def _module_scale(matrix_size: int) -> int:
    total_modules = matrix_size + (QUIET_ZONE_MODULES * 2)
    scale = 8
    while total_modules * scale < PRINT_MIN_PIXELS:
        scale += 1
    return scale


def render_qr_svg(url: str, branded: bool = False) -> str:
    matrix = _qr_matrix(url)
    size = len(matrix)
    scale = _module_scale(size)
    dimension = (size + QUIET_ZONE_MODULES * 2) * scale
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{dimension}" height="{dimension}" viewBox="0 0 {dimension} {dimension}" shape-rendering="crispEdges">',
        f'<rect width="{dimension}" height="{dimension}" fill="#ffffff"/>',
    ]
    for row_index, row in enumerate(matrix):
        for col_index, module in enumerate(row):
            if not module:
                continue
            x = (col_index + QUIET_ZONE_MODULES) * scale
            y = (row_index + QUIET_ZONE_MODULES) * scale
            parts.append(f'<rect x="{x}" y="{y}" width="{scale}" height="{scale}" fill="#000000"/>')
    if branded:
        parts.append(_branded_logo_svg(size, scale))
    parts.append("</svg>")
    return "".join(parts)


def _branded_logo_svg(matrix_size: int, scale: int) -> str:
    logo_modules = BRANDED_LOGO_MODULES
    start = QUIET_ZONE_MODULES + ((matrix_size - logo_modules) // 2)
    x = start * scale
    y = start * scale
    box = logo_modules * scale
    inset = max(2, scale // 2)
    mark = box - (inset * 2)
    font_size = max(12, int(mark * 0.62))
    return (
        f'<rect x="{x}" y="{y}" width="{box}" height="{box}" fill="#ffffff"/>'
        f'<rect x="{x + inset}" y="{y + inset}" width="{mark}" height="{mark}" rx="{max(2, scale // 3)}" fill="#201F1C"/>'
        f'<text x="{x + box / 2}" y="{y + box / 2}" text-anchor="middle" dominant-baseline="central" '
        f'font-family="Georgia, serif" font-size="{font_size}" fill="#F8F7F4">P</text>'
    )


def render_qr_png(url: str, branded: bool = False) -> bytes:
    matrix = _qr_matrix(url)
    size = len(matrix)
    scale = _module_scale(size)
    dimension = (size + QUIET_ZONE_MODULES * 2) * scale
    pixels = bytearray(dimension * dimension)
    for row_index, row in enumerate(matrix):
        for col_index, module in enumerate(row):
            if not module:
                continue
            x0 = (col_index + QUIET_ZONE_MODULES) * scale
            y0 = (row_index + QUIET_ZONE_MODULES) * scale
            for y in range(y0, y0 + scale):
                start = y * dimension + x0
                pixels[start : start + scale] = b"\x01" * scale
    if branded:
        _paint_branded_logo(pixels, dimension, size, scale)
    return _png_from_modules(pixels, dimension)


def _paint_branded_logo(pixels: bytearray, dimension: int, matrix_size: int, scale: int) -> None:
    logo_modules = BRANDED_LOGO_MODULES
    start = (QUIET_ZONE_MODULES + ((matrix_size - logo_modules) // 2)) * scale
    box = logo_modules * scale
    inset = max(2, scale // 2)
    for y in range(start, start + box):
        row = y * dimension
        for x in range(start, start + box):
            pixels[row + x] = 0
    mark_start = start + inset
    mark_end = start + box - inset
    for y in range(mark_start, mark_end):
        row = y * dimension
        for x in range(mark_start, mark_end):
            pixels[row + x] = 2


def _png_from_modules(pixels: bytearray, dimension: int) -> bytes:
    raw = bytearray()
    palette = {
        0: b"\xff\xff\xff",
        1: b"\x00\x00\x00",
        2: b"\x20\x1f\x1c",
    }
    for y in range(dimension):
        raw.append(0)
        row = y * dimension
        for x in range(dimension):
            raw.extend(palette[pixels[row + x]])

    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", dimension, dimension, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
        + chunk(b"IEND", b"")
    )


def image_response_bytes(url: str, image_format: str, branded: bool) -> tuple[bytes, str, str]:
    if image_format == "svg":
        body = render_qr_svg(url, branded=branded).encode("utf-8")
        return body, "image/svg+xml", "svg"
    if image_format == "png":
        return render_qr_png(url, branded=branded), "image/png", "png"
    raise HTTPException(status_code=422, detail="QR format must be png or svg.")
