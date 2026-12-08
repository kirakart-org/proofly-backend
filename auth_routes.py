import hashlib
import os
import secrets
import smtplib
import uuid
import logging
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage

import os
import resend
import jwt
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.security import HTTPAuthorizationCredentials
from pwdlib import PasswordHash
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from database import get_db
from models import User, AuthSession, AuthActionToken
from schemas import (
    RegisterRequest, LoginRequest, UserResponse,
    ForgotPasswordRequest, ResetPasswordRequest, ChangePasswordRequest,
)
from security import get_current_user, security
from subscription_service import create_trial
from referral_service import (
    get_or_create_referral_code,
    attach_referral,
)
from models import User, AuthSession, AuthActionToken, AICreditWallet
router = APIRouter(prefix="/api/v1/auth", tags=["Authentication"])
password_hash = PasswordHash.recommended()
logger = logging.getLogger(__name__)

ACCESS_MINUTES = 15
SESSION_HOURS = 24
RESET_MINUTES = 30
REFRESH_COOKIE = "proofly_refresh"
COOKIE_PATH = "/api/v1/auth"


def utcnow():
    return datetime.now(timezone.utc)


def get_jwt_settings():
    secret = os.getenv("JWT_SECRET")
    if not secret:
        raise RuntimeError("JWT_SECRET is not configured")
    return secret, os.getenv("JWT_ALGORITHM", "HS256")


def hash_token(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def encode_token(claims: dict) -> str:
    secret, algorithm = get_jwt_settings()
    return jwt.encode(claims, secret, algorithm=algorithm)


def make_access_token(user_id: int, session_id: str) -> str:
    now = utcnow()
    return encode_token({
        "sub": str(user_id),
        "sid": session_id,
        "typ": "access",
        "iat": now,
        "exp": now + timedelta(minutes=ACCESS_MINUTES),
    })


def make_refresh_token(user_id: int, session_id: str, expires_at: datetime) -> str:
    now = utcnow()
    return encode_token({
        "sub": str(user_id),
        "sid": session_id,
        "typ": "refresh",
        "iat": now,
        "exp": expires_at,
        "jti": secrets.token_urlsafe(16),
    })


def set_refresh_cookie(response: Response, token: str):
    domain = os.getenv("AUTH_COOKIE_DOMAIN") or None
    response.set_cookie(
        key=REFRESH_COOKIE,
        value=token,
        max_age=SESSION_HOURS * 60 * 60,
        expires=SESSION_HOURS * 60 * 60,
        path=COOKIE_PATH,
        domain=domain,
        secure=os.getenv("AUTH_COOKIE_SECURE", "true").lower() == "true",
        httponly=True,
        samesite=os.getenv("AUTH_COOKIE_SAMESITE", "lax").lower(),
    )


def clear_refresh_cookie(response: Response):
    response.delete_cookie(
        key=REFRESH_COOKIE,
        path=COOKIE_PATH,
        domain=os.getenv("AUTH_COOKIE_DOMAIN") or None,
        secure=os.getenv("AUTH_COOKIE_SECURE", "true").lower() == "true",
        httponly=True,
        samesite=os.getenv("AUTH_COOKIE_SAMESITE", "lax").lower(),
    )


def issue_session(user: User, request: Request, response: Response, db: Session):
    session_id = str(uuid.uuid4())
    expires_at = utcnow() + timedelta(hours=SESSION_HOURS)
    refresh_token = make_refresh_token(user.id, session_id, expires_at)

    auth_session = AuthSession(
        id=session_id,
        user_id=user.id,
        refresh_token_hash=hash_token(refresh_token),
        expires_at=expires_at,
        user_agent=request.headers.get("user-agent", "")[:1000] or None,
        ip_address=request.client.host if request.client else None,
    )
    db.add(auth_session)
    db.commit()

    set_refresh_cookie(response, refresh_token)
    return make_access_token(user.id, session_id)


def decode_refresh_token(raw: str):
    secret, algorithm = get_jwt_settings()
    try:
        payload = jwt.decode(
            raw,
            secret,
            algorithms=[algorithm],
            options={"require": ["sub", "exp", "sid", "typ", "jti"]},
        )
        if payload.get("typ") != "refresh":
            raise HTTPException(status_code=401, detail="Invalid refresh token")
        return int(payload["sub"]), str(payload["sid"])
    except HTTPException:
        raise
    except (jwt.InvalidTokenError, KeyError, ValueError, TypeError):
        raise HTTPException(status_code=401, detail="Refresh session expired; log in again")


def current_session_id(credentials: HTTPAuthorizationCredentials) -> str:
    secret, algorithm = get_jwt_settings()
    try:
        payload = jwt.decode(credentials.credentials, secret, algorithms=[algorithm])
        return str(payload["sid"])
    except Exception:
        raise HTTPException(status_code=401, detail="Invalid access token")



def send_email(to_email: str, subject: str, body: str) -> None:
    api_key = os.getenv("RESEND_API_KEY")
    from_email = os.getenv("SMTP_FROM")

    if not api_key or not from_email:
        raise RuntimeError("Resend email configuration is missing.")

    resend.api_key = api_key

    response = resend.Emails.send({
        "from": from_email,
        "to": [to_email],
        "subject": subject,
        "text": body,
    })

    if not response or not response.get("id"):
        raise RuntimeError("Email provider did not confirm sending.")


def revoke_user_sessions(db: Session, user_id: int, except_session_id: str = None):
    query = db.query(AuthSession).filter(
        AuthSession.user_id == user_id,
        AuthSession.revoked_at.is_(None),
    )
    if except_session_id:
        query = query.filter(AuthSession.id != except_session_id)
    query.update({AuthSession.revoked_at: utcnow()}, synchronize_session=False)



@router.post("/register")
def register(
    data: RegisterRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db)
):
    email = str(data.email).strip().lower()

    # 1. Check whether the email already exists
    if db.query(User.id).filter(User.email == email).first():
        raise HTTPException(
            status_code=409,
            detail="Email already registered"
        )

    # 2. Create user
    user = User(
        name=data.name.strip(),
        email=email,
        hashed_password=password_hash.hash(data.password),
    )

    try:
        db.add(user)
        db.flush()

        # 3. Generate referral code
        get_or_create_referral_code(
            db,
            user,
            commit=False
        )

        # 4. Attach referral if provided
        attach_referral(
            db,
            user,
            data.referral_code,
            commit=False
        )

        # Save user and referral information
        db.commit()
        db.refresh(user)

    except IntegrityError as exc:
        db.rollback()

        logger.exception(
            "Registration integrity error for email=%s",
            email
        )

        if db.query(User.id).filter(User.email == email).first():
            raise HTTPException(
                status_code=409,
                detail="Email already registered"
            )

        raise HTTPException(
            status_code=409,
            detail=f"Unable to register with those details: {getattr(exc, 'orig', exc)}",
        )

    except Exception as exc:
        db.rollback()

        logger.exception(
            "Registration failed for email=%s",
            email
        )

        raise HTTPException(
            status_code=500,
            detail=f"Registration failed: {exc}",
        )

    # 5. Create 30-day free trial
    try:
        trial = create_trial(db, user.id)

    except Exception as exc:
        db.rollback()

        logger.exception(
            "Trial creation failed for user_id=%s",
            user.id
        )

        raise HTTPException(
            status_code=500,
            detail="User created, but trial creation failed."
        )

    # 6. Create AI credit wallet
    try:
        existing_wallet = db.query(AICreditWallet).filter(
            AICreditWallet.user_id == user.id
        ).first()

        if not existing_wallet:
            wallet = AICreditWallet(
                user_id=user.id,
                monthly_credits_balance=100,
                purchased_credits_balance=0,
                monthly_credit_allowance=100,
                billing_period_start=trial.trial_start,
                billing_period_end=trial.trial_end,
            )
            db.add(wallet)
        else:
            # Backfill missing trial dates without changing either credit balance.
            if existing_wallet.billing_period_start is None:
                existing_wallet.billing_period_start = trial.trial_start
            if existing_wallet.billing_period_end is None:
                existing_wallet.billing_period_end = trial.trial_end
            existing_wallet.monthly_credit_allowance = 100

        db.commit()

    except Exception as exc:
        db.rollback()

        logger.exception(
            "AI wallet creation failed for user_id=%s",
            user.id
        )

        raise HTTPException(
            status_code=500,
            detail="User created, but AI wallet creation failed."
        )

    # 7. Create authentication session
    access_token = issue_session(
        user,
        request,
        response,
        db
    )

    # 8. Return registration response
    return {
        "access_token": access_token,
        "token_type": "bearer",
        "expires_in": ACCESS_MINUTES * 60,
        "session_expires_in": SESSION_HOURS * 60 * 60,
        "user": UserResponse.model_validate(user),
    }



@router.post("/login")
def login(data: LoginRequest, request: Request, response: Response, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.email == str(data.email).lower()).first()
    if not user or not password_hash.verify(data.password, user.hashed_password):
        raise HTTPException(status_code=401, detail="Invalid email or password")

    access_token = issue_session(user, request, response, db)
    return {
        "access_token": access_token,
        "token_type": "bearer",
        "expires_in": ACCESS_MINUTES * 60,
        "session_expires_in": SESSION_HOURS * 60 * 60,
        "user": UserResponse.model_validate(user),
    }


@router.post("/refresh")
def refresh(request: Request, response: Response, db: Session = Depends(get_db)):
    raw = request.cookies.get(REFRESH_COOKIE)
    if not raw:
        raise HTTPException(status_code=401, detail="Refresh session missing; log in again")

    user_id, session_id = decode_refresh_token(raw)
    auth_session = db.query(AuthSession).filter(
        AuthSession.id == session_id,
        AuthSession.user_id == user_id,
    ).first()

    if not auth_session or auth_session.revoked_at or auth_session.expires_at <= utcnow():
        clear_refresh_cookie(response)
        raise HTTPException(status_code=401, detail="Session expired; log in again")

    # Refresh token rotation: a previously used token is rejected and the session revoked.
    if not secrets.compare_digest(auth_session.refresh_token_hash, hash_token(raw)):
        auth_session.revoked_at = utcnow()
        db.commit()
        clear_refresh_cookie(response)
        raise HTTPException(status_code=401, detail="Refresh token reused; log in again")

    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        clear_refresh_cookie(response)
        raise HTTPException(status_code=401, detail="User not found")

    new_refresh = make_refresh_token(user_id, session_id, auth_session.expires_at)
    auth_session.refresh_token_hash = hash_token(new_refresh)
    auth_session.last_used_at = utcnow()
    db.commit()

    set_refresh_cookie(response, new_refresh)
    return {
        "access_token": make_access_token(user_id, session_id),
        "token_type": "bearer",
        "expires_in": ACCESS_MINUTES * 60,
    }


@router.post("/logout")
def logout(
    response: Response,
    credentials: HTTPAuthorizationCredentials = Depends(security),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    sid = current_session_id(credentials)
    session = db.query(AuthSession).filter(
        AuthSession.id == sid,
        AuthSession.user_id == current_user.id,
    ).first()
    if session and not session.revoked_at:
        session.revoked_at = utcnow()
        db.commit()
    clear_refresh_cookie(response)
    return {"message": "Successfully logged out"}


@router.post("/logout-all")
def logout_all(response: Response, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    revoke_user_sessions(db, current_user.id)
    db.commit()
    clear_refresh_cookie(response)
    return {"message": "All sessions have been logged out"}


@router.get("/me")
def get_me(current_user: User = Depends(get_current_user)):
    return {"user": UserResponse.model_validate(current_user)}


@router.get("/sessions")
def list_sessions(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    sessions = db.query(AuthSession).filter(
        AuthSession.user_id == current_user.id,
        AuthSession.revoked_at.is_(None),
        AuthSession.expires_at > utcnow(),
    ).order_by(AuthSession.created_at.desc()).all()
    return {
        "sessions": [
            {
                "id": s.id,
                "created_at": s.created_at,
                "last_used_at": s.last_used_at,
                "expires_at": s.expires_at,
                "user_agent": s.user_agent,
                "ip_address": s.ip_address,
            }
            for s in sessions
        ]
    }


@router.delete("/sessions/{session_id}")
def revoke_session(session_id: str, response: Response, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    session = db.query(AuthSession).filter(
        AuthSession.id == session_id,
        AuthSession.user_id == current_user.id,
        AuthSession.revoked_at.is_(None),
    ).first()
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")
    session.revoked_at = utcnow()
    db.commit()
    return {"message": "Session revoked"}



@router.post("/forgot-password")
def forgot_password(
    data: ForgotPasswordRequest,
    db: Session = Depends(get_db),
):
    email = str(data.email).strip().lower()

    user = db.query(User).filter(
        User.email == email
    ).first()

    # Return an explicit error if the account doesn't exist.
    if not user:
        raise HTTPException(
            status_code=404,
            detail="No account found with this email address.",
        )

    raw_token = secrets.token_urlsafe(32)

    token_row = AuthActionToken(
        user_id=user.id,
        purpose="password_reset",
        token_hash=hash_token(raw_token),
        expires_at=utcnow() + timedelta(minutes=RESET_MINUTES),
    )

    db.add(token_row)
    db.commit()
    db.refresh(token_row)

    frontend_url = os.getenv(
        "FRONTEND_URL",
        "https://prooflynk.app",
    ).rstrip("/")

    reset_url = (
        f"{frontend_url}/reset-password"
        f"?token={raw_token}"
    )

    email_body = f"""
Hello,

We received a request to reset your Prooflynk password.

Click the link below to reset your password:

{reset_url}

This link expires in {RESET_MINUTES} minutes and can only be used once.

If you did not request this, you can ignore this email.

Thanks,
Prooflynk Team
"""

    try:
        send_email(
            to_email=user.email,
            subject="Reset your Prooflynk password",
            body=email_body,
        )

    except Exception as exc:
        logger.exception(
            "Failed to send password reset email for user ID %s",
            user.id,
        )

        # Remove the reset token if email delivery failed.
        db.delete(token_row)
        db.commit()

        raise HTTPException(
            status_code=502,
            detail=f"Email delivery failed: {str(exc)}",
        )

    return {
        "message": "Password reset email sent successfully.",
        "email": user.email,
    }


@router.post("/reset-password")
def reset_password(data: ResetPasswordRequest, response: Response, db: Session = Depends(get_db)):
    token_hash = hash_token(data.token)
    action = db.query(AuthActionToken).filter(
        AuthActionToken.token_hash == token_hash,
        AuthActionToken.purpose == "password_reset",
        AuthActionToken.used_at.is_(None),
        AuthActionToken.expires_at > utcnow(),
    ).first()
    if not action:
        raise HTTPException(status_code=400, detail="Reset link is invalid or expired")

    user = db.query(User).filter(User.id == action.user_id).first()
    if not user:
        raise HTTPException(status_code=400, detail="Reset link is invalid or expired")

    user.hashed_password = password_hash.hash(data.new_password)
    action.used_at = utcnow()
    revoke_user_sessions(db, user.id)
    db.commit()
    clear_refresh_cookie(response)
    return {"message": "Password has been reset. Please log in again."}


@router.post("/change-password")
def change_password(
    data: ChangePasswordRequest,
    response: Response,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not password_hash.verify(data.current_password, current_user.hashed_password):
        raise HTTPException(status_code=400, detail="Current password is incorrect")
    if data.current_password == data.new_password:
        raise HTTPException(status_code=400, detail="Choose a different new password")

    current_user.hashed_password = password_hash.hash(data.new_password)
    revoke_user_sessions(db, current_user.id)
    db.commit()
    clear_refresh_cookie(response)
    return {"message": "Password changed. Please log in again."}


@router.get("/sessions")
def get_sessions(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    sessions = (
        db.query(AuthSession)
        .filter(
            AuthSession.user_id == current_user.id,
            AuthSession.revoked_at.is_(None),
        )
        .all()
    )

    return [
        {
            "id": session.id,
            "created_at": session.created_at,
            "expires_at": session.expires_at,
        }
        for session in sessions
    ]