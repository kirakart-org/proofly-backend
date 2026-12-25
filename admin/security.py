import os
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import jwt
from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pwdlib import PasswordHash
from sqlalchemy.orm import Session

from database import get_db
from admin.models import AdminSession, AdminUser

bearer = HTTPBearer(auto_error=False)
password_hash = PasswordHash.recommended()


def _settings():
    secret = os.getenv("ADMIN_JWT_SECRET")
    if not secret or len(secret) < 32:
        raise RuntimeError("ADMIN_JWT_SECRET must be configured with at least 32 characters")
    algorithm = os.getenv("ADMIN_JWT_ALGORITHM", "HS256")
    minutes = int(os.getenv("ADMIN_ACCESS_TOKEN_MINUTES", "30"))
    hours = int(os.getenv("ADMIN_SESSION_HOURS", "12"))
    return secret, algorithm, minutes, hours


def issue_admin_token(db: Session, admin: AdminUser, request: Request):
    secret, algorithm, minutes, hours = _settings()
    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(minutes=minutes)
    session_expires = now + timedelta(hours=hours)
    session_id = str(uuid4())

    session = AdminSession(
        id=session_id,
        admin_user_id=admin.id,
        expires_at=session_expires,
        ip_address=(request.client.host if request.client else None),
        user_agent=request.headers.get("user-agent", "")[:500] or None,
    )
    db.add(session)
    admin.last_login_at = now
    db.commit()
    db.refresh(admin)

    token = jwt.encode(
        {"sub": str(admin.id), "sid": session_id, "typ": "admin_access",
         "iat": now, "exp": min(expires_at, session_expires)},
        secret,
        algorithm=algorithm,
    )
    return token, min(expires_at, session_expires)


def get_current_admin(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: Session = Depends(get_db),
) -> AdminUser:
    if not credentials or credentials.scheme.lower() != "bearer":
        raise HTTPException(status_code=401, detail="Admin authentication required")
    try:
        secret, algorithm, _, _ = _settings()
        payload = jwt.decode(
            credentials.credentials, secret, algorithms=[algorithm],
            options={"require": ["sub", "sid", "exp", "typ"]},
        )
        if payload.get("typ") != "admin_access":
            raise HTTPException(status_code=401, detail="Invalid admin access token")
        admin_id = int(payload["sub"])
        session_id = str(payload["sid"])
    except HTTPException:
        raise
    except (jwt.InvalidTokenError, ValueError, TypeError, KeyError):
        raise HTTPException(status_code=401, detail="Invalid or expired admin token")

    now = datetime.now(timezone.utc)
    session = db.query(AdminSession).filter(
        AdminSession.id == session_id,
        AdminSession.admin_user_id == admin_id,
        AdminSession.revoked_at.is_(None),
        AdminSession.expires_at > now,
    ).first()
    if not session:
        raise HTTPException(status_code=401, detail="Admin session expired or revoked")

    admin = db.query(AdminUser).filter(
        AdminUser.id == admin_id, AdminUser.is_active.is_(True)
    ).first()
    if not admin:
        raise HTTPException(status_code=401, detail="Admin account inactive or not found")
    return admin


def revoke_admin_session(db: Session, token: str):
    try:
        secret, algorithm, _, _ = _settings()
        payload = jwt.decode(token, secret, algorithms=[algorithm],
                             options={"require": ["sub", "sid", "exp", "typ"]})
        if payload.get("typ") != "admin_access":
            return
        session = db.query(AdminSession).filter(
            AdminSession.id == str(payload["sid"]),
            AdminSession.admin_user_id == int(payload["sub"]),
            AdminSession.revoked_at.is_(None),
        ).first()
        if session:
            session.revoked_at = datetime.now(timezone.utc)
            db.commit()
    except (jwt.InvalidTokenError, ValueError, TypeError, KeyError):
        return
