import os

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError

from google.oauth2 import id_token
from google.auth.transport import requests

from database import get_db
from models import User
from auth_routes import (
    issue_session,
    ACCESS_MINUTES,
    SESSION_HOURS,
)
from subscription_service import create_trial


router = APIRouter(
    prefix="/api/v1/auth",
    tags=["Authentication"],
)

GOOGLE_CLIENT_ID = os.getenv("GOOGLE_CLIENT_ID")


class GoogleLoginRequest(BaseModel):
    credential: str


@router.post("/google")
def google_login(
    data: GoogleLoginRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    if not GOOGLE_CLIENT_ID:
        raise HTTPException(
            status_code=500,
            detail="Google client ID is not configured",
        )

    # Verify the Google ID token
    try:
        google_user = id_token.verify_oauth2_token(
            data.credential,
            requests.Request(),
            GOOGLE_CLIENT_ID,
        )
    except Exception:
        raise HTTPException(
            status_code=401,
            detail="Invalid Google token",
        )

    google_sub = google_user.get("sub")
    email = google_user.get("email", "").strip().lower()
    name = google_user.get("name") or "Google User"

    if not google_sub or not email:
        raise HTTPException(
            status_code=401,
            detail="Google account information is incomplete",
        )

    if not google_user.get("email_verified"):
        raise HTTPException(
            status_code=401,
            detail="Google email is not verified",
        )

    is_new_user = False

    # First: find the user already linked to this Google account
    user = (
        db.query(User)
        .filter(User.google_sub == google_sub)
        .first()
    )

    if not user:
        # Next: find an existing account using the same email
        user = (
            db.query(User)
            .filter(User.email == email)
            .first()
        )

        if user:
            if user.google_sub and user.google_sub != google_sub:
                raise HTTPException(
                    status_code=409,
                    detail="This account is linked to another Google account",
                )

            # Link Google to the existing email/password account
            user.google_sub = google_sub
            user.auth_provider = "google"

        else:
            # Create a user only when the email does not already exist
            user = User(
                name=name,
                email=email,
                hashed_password=None,
                google_sub=google_sub,
                auth_provider="google",
            )
            db.add(user)
            is_new_user = True

    # Save the user or Google account link
    try:
        db.commit()
        db.refresh(user)

    except IntegrityError:
        db.rollback()

        # Handle a simultaneous Google login/account creation
        user = (
            db.query(User)
            .filter(User.google_sub == google_sub)
            .first()
        )

        if not user:
            user = (
                db.query(User)
                .filter(User.email == email)
                .first()
            )

        if not user:
            raise HTTPException(
                status_code=409,
                detail="Unable to link Google account. Please try again.",
            )

        if user.google_sub and user.google_sub != google_sub:
            raise HTTPException(
                status_code=409,
                detail="This account is linked to another Google account",
            )

        user.google_sub = google_sub
        user.auth_provider = "google"

        try:
            db.commit()
            db.refresh(user)
        except IntegrityError:
            db.rollback()
            raise HTTPException(
                status_code=409,
                detail="Google account is already linked",
            )

        # This request recovered an existing account, not a new one
        is_new_user = False

    # Create the trial only for a newly created Google user
    if is_new_user:
        create_trial(db, user.id)

    # IMPORTANT: use the same session system as email/password login
    access_token = issue_session(
        user=user,
        request=request,
        response=response,
        db=db,
    )

    return {
        "message": "Google authentication successful",
        "access_token": access_token,
        "token_type": "bearer",
        "expires_in": ACCESS_MINUTES * 60,
        "session_expires_in": SESSION_HOURS * 60 * 60,
        "user": {
            "id": user.id,
            "name": user.name,
            "email": user.email,
        },
    }