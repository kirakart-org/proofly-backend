import os

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError

from google.oauth2 import id_token
from google.auth.transport import requests

from database import get_db
from models import User
from security import create_access_token


router = APIRouter(
    prefix="/api/v1/auth",
    tags=["Auth"],
)

GOOGLE_CLIENT_ID = os.getenv("GOOGLE_CLIENT_ID")


class GoogleLoginRequest(BaseModel):
    credential: str


@router.post("/google")
def google_login(
    data: GoogleLoginRequest,
    db: Session = Depends(get_db),
):
    # 1. Verify Google credential
    if not GOOGLE_CLIENT_ID:
        raise HTTPException(
            status_code=500,
            detail="Google client ID is not configured",
        )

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

    # 2. Get verified Google user information
    google_sub = google_user.get("sub")
    email = google_user.get("email", "").lower().strip()
    name = google_user.get("name", "Google User")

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

    # 3. Check whether this Google account is already linked
    user = (
        db.query(User)
        .filter(User.google_sub == google_sub)
        .first()
    )

    if not user:
        # 4. Check whether this email already exists
        user = (
            db.query(User)
            .filter(User.email == email)
            .first()
        )

        if user:
            # Existing account: link Google to it
            if user.google_sub and user.google_sub != google_sub:
                raise HTTPException(
                    status_code=409,
                    detail="This account is already linked to another Google account",
                )

            user.google_sub = google_sub
            user.auth_provider = "google"

        else:
            # 5. Create a new account only when email doesn't exist
            user = User(
                name=name,
                email=email,
                hashed_password=None,
                google_sub=google_sub,
                auth_provider="google",
            )

            db.add(user)
            is_new_user = True

    # 6. Save user or Google account link
    try:
        db.commit()
        db.refresh(user)

    except IntegrityError:
        db.rollback()

        # Handle possible concurrent signup/login request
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
                detail="This account is already linked to another Google account",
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

    # 7. Generate JWT using your existing function
    access_token = create_access_token(user.id)

    # 8. Return token and user information to frontend
    return {
        "message": "Google authentication successful",
        "access_token": access_token,
        "token_type": "bearer",
        "user_id": user.id,
        "user": {
            "id": user.id,
            "name": user.name,
            "email": user.email,
        },
    }