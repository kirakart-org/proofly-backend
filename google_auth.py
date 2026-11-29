import os
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError

from google.oauth2 import id_token
from google.auth.transport import requests

from database import get_db
from models import User, AuthSession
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
    # 1. Verify Google token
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

    # 2. Extract Google account details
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

    # 3. Find existing Google-linked user
    user = (
        db.query(User)
        .filter(User.google_sub == google_sub)
        .first()
    )

    if not user:
        # 4. Find existing account by email
        user = (
            db.query(User)
            .filter(User.email == email)
            .first()
        )

        if user:
            # Link Google to the existing account
            if user.google_sub and user.google_sub != google_sub:
                raise HTTPException(
                    status_code=409,
                    detail="This account is linked to another Google account",
                )

            user.google_sub = google_sub
            user.auth_provider = "google"

        else:
            # 5. Create a new user only if email doesn't exist
            user = User(
                name=name,
                email=email,
                hashed_password=None,
                google_sub=google_sub,
                auth_provider="google",
            )

            db.add(user)

    # 6. Save user/account linking
    try:
        db.commit()
        db.refresh(user)

    except IntegrityError:
        db.rollback()

        # Recheck in case another request created/linked the account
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

    # 7. Create authentication session
    session_id = str(uuid4())

    expires_at = (
        datetime.now(timezone.utc) + timedelta(days=7)
    )

    auth_session = AuthSession(
        id=session_id,
        user_id=user.id,
        expires_at=expires_at,
    )

    db.add(auth_session)
    db.commit()

    # 8. Generate access token with required claims
    access_token = create_access_token(
        user_id=user.id,
        session_id=session_id,
        expires_at=expires_at,
    )

    # 9. Return response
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