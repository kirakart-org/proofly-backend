"""Authenticated QR management and public scan redirects."""

from fastapi import APIRouter, Depends, Query
from fastapi.responses import RedirectResponse, Response
from sqlalchemy.orm import Session

from database import get_db
from models import User
from qr_service import (
    image_response_bytes,
    owned_business_or_404,
    qr_payload,
    require_qr_style,
    resolve_qr_destination,
)
from security import get_current_user

router = APIRouter(tags=["QR"])


@router.get("/api/v1/business/{business_id}/qr")
def get_business_qr(
    business_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    business = owned_business_or_404(db, business_id, current_user.id)
    return qr_payload(db, business, current_user.id)


@router.get("/api/v1/business/{business_id}/qr/{image_format}")
def download_business_qr(
    business_id: int,
    image_format: str,
    style: str = Query("plain"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    business = owned_business_or_404(db, business_id, current_user.id)
    payload = qr_payload(db, business, current_user.id)
    normalized_style = require_qr_style(payload["capabilities"], image_format, style)
    body, media_type, extension = image_response_bytes(
        payload["qr_url"],
        image_format,
        branded=normalized_style == "branded",
    )
    filename = f"{business.username}-prooflynk-qr.{extension}"
    return Response(
        content=body,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/api/v1/qr/{identifier}")
def redirect_qr_scan(identifier: str, db: Session = Depends(get_db)):
    destination = resolve_qr_destination(db, identifier)
    return RedirectResponse(url=destination, status_code=302)


@router.get("/api/v1/qr/{identifier}/destination")
def get_qr_destination(identifier: str, db: Session = Depends(get_db)):
    destination = resolve_qr_destination(db, identifier)
    return {"redirect_url": destination}
