import os

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from google.oauth2 import id_token
from google.auth.transport import requests

from database import get_db
from models import User
from security import create_access_token

router = APIRouter(prefix="/api/v1/auth", tags=["Auth"])

GOOGLE_CLIENT_ID = os.getenv("GOOGLE_CLIENT_ID")


class GoogleLoginRequest(BaseModel):
    credential: str


@router.post("/google")
def google_login(
    data: GoogleLoginRequest,
    db: Session = Depends(get_db),
):
    try:
        google_user = id_token.verify_oauth2_token(
            data.credential,
            requests.Request(),
            GOOGLE_CLIENT_ID,
        )
    except Exception:
        raise HTTPException(
            status_code=401,
            detail="Invalid Google token"
        )

    google_sub = google_user["sub"]
    email = google_user["email"].lower()
    name = google_user.get("name", "Google User")

    if not google_user.get("email_verified"):
        raise HTTPException(
            status_code=401,
            detail="Google email is not verified"
        )

    user = (
        db.query(User)
        .filter(User.google_sub == google_sub)
        .first()
    )

    if not user:
        existing_user = (
            db.query(User)
            .filter(User.email == email)
            .first()
        )

        if existing_user:
            raise HTTPException(
                status_code=409,
                detail=(
                    "This email already has an account. "
                    "Please log in using your existing method."
                )
            )

        user = User(
            name=name,
            email=email,
            hashed_password=None,
            google_sub=google_sub,
            auth_provider="google",
        )

        db.add(user)
        db.commit()
        db.refresh(user)

    # TODO: Use your existing JWT creation function here.
    # TODO: If this is a new user, create the 30-day trial
    # using your existing trial subscription function.

    access_token = create_access_token(
    data={"sub": str(user.id)}
)

    return {
        "message": "Google authentication successful",
        "access_token": access_token,
        "token_type": "bearer",
        "user": {
            "id": user.id,
            "name": user.name,
            "email": user.email,
        }
    }