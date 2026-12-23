
from fastapi import APIRouter, Depends, HTTPException, Query, Header
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from database import get_db
from models import User
from security import get_current_user

from ai.website_builder.config import AI_MOCK_MODE
from ai.website_builder.graph.workflow import run_website_builder
from ai.website_builder.services.context_service import build_business_context
from ai.website_builder.services.credit_service import (
    deduct_generation_credits,
    refund_generation_credits,
    get_wallet_balance,
)
from ai.website_builder.services.event_service import (
    add_event,
    get_session_events,
)
from ai.website_builder.services.session_generation_service import (
    run_session_website_generation,
)
from ai.website_builder.services.session_service import (
    create_session,
    get_session,
    list_business_sessions,
)
from ai.website_builder.services.websocket_manager import (
    website_builder_manager,
)
import os
import jwt

from datetime import datetime, timezone
from uuid import uuid4

from fastapi import WebSocket, WebSocketDisconnect

from database import SessionLocal
from models import AuthSession, AIWebsiteSession

from ai.website_builder.services.message_service import (
    add_message,
    get_session_messages,
)

from ai.website_builder.services.event_service import (
    get_session_events,
)

from ai.website_builder.schemas.session import (
    CreateSessionRequest,
    SessionResponse,
    CreateMessageRequest,
    MessageResponse,
    EventResponse,
)


router = APIRouter(
    prefix="/api/v1/ai/website-builder",
    tags=["AI Website Builder"],
)


# --------------------------------------------------
# EXISTING WEBSITE GENERATION REQUEST
# --------------------------------------------------

class WebsiteGenerationRequest(BaseModel):
    business_id: int = Field(gt=0)


# --------------------------------------------------
# GENERATE WEBSITE (EXISTING ENDPOINT)
# --------------------------------------------------

@router.post("/generate")
def generate_website(
    request: WebsiteGenerationRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
):
    """Legacy generation endpoint; credit charging also applies here."""
    context_result = build_business_context(
        db=db,
        user_id=current_user.id,
        business_id=request.business_id,
    )
    if not context_result:
        raise HTTPException(status_code=404, detail="Business not found")

    request_key = idempotency_key or str(uuid4())
    reference_id = f"legacy-generation:{current_user.id}:{request.business_id}:{request_key}"
    if len(reference_id) > 150:
        raise HTTPException(status_code=400, detail="Idempotency-Key is too long")

    deduction = deduct_generation_credits(db, current_user.id, reference_id)
    if deduction.get("already_processed"):
        raise HTTPException(
            status_code=409,
            detail="This generation request was already charged. Use a new Idempotency-Key for a new attempt.",
        )

    try:
        state = {
            "user_id": current_user.id,
            "business_id": request.business_id,
            **context_result,
            "generation_status": "initialized",
            "retry_count": 0,
            "validation_errors": [],
        }
        state = run_website_builder(state)

        if state.get("generation_status") != "completed":
            raise RuntimeError("Website generation did not complete successfully")

        return {
            "success": True,
            "business_id": request.business_id,
            "generation_status": state.get("generation_status"),
            "ai_mode": "mock" if AI_MOCK_MODE else "live",
            "business_analysis": state.get("business_analysis"),
            "website_plan": state.get("website_plan"),
            "generated_content": state.get("generated_content"),
            "validation_errors": state.get("validation_errors", []),
            "credits_deducted": deduction.get("credits_deducted", 10),
            "wallet": get_wallet_balance(db, current_user.id),
        }
    except Exception as exc:
        db.rollback()
        try:
            refund = refund_generation_credits(db, current_user.id, reference_id)
        except Exception as refund_exc:
            print(f"CRITICAL: credit refund failed for {reference_id}: {refund_exc}")
            raise HTTPException(
                status_code=500,
                detail="Generation failed; automatic credit refund could not be confirmed. Please contact support.",
            ) from exc

        if isinstance(exc, HTTPException):
            raise exc
        if isinstance(exc, ValueError):
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        raise HTTPException(
            status_code=500,
            detail={
                "message": "Website generation failed. Credits were refunded.",
                "wallet": refund,
            },
        ) from exc


# --------------------------------------------------
# CREATE AI SESSION
# --------------------------------------------------

@router.post(
    "/sessions",
    response_model=SessionResponse,
    status_code=201,
)
def create_ai_session(
    request: CreateSessionRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    try:
        return create_session(
            db=db,
            user_id=current_user.id,
            business_id=request.business_id,
        )

    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


# --------------------------------------------------
# GET SINGLE AI SESSION
# --------------------------------------------------

@router.get(
    "/sessions/{session_id}",
    response_model=SessionResponse,
)
def retrieve_ai_session(
    session_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    session = get_session(
        db=db,
        user_id=current_user.id,
        session_id=session_id,
    )

    if not session:
        raise HTTPException(
            status_code=404,
            detail="AI website session not found",
        )

    return session


# --------------------------------------------------
# LIST BUSINESS SESSIONS
# --------------------------------------------------

@router.get(
    "/businesses/{business_id}/sessions",
    response_model=list[SessionResponse],
)
def retrieve_business_sessions(
    business_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return list_business_sessions(
        db=db,
        user_id=current_user.id,
        business_id=business_id,
    )


# --------------------------------------------------
# ADD CONVERSATION MESSAGE
# --------------------------------------------------

@router.post(
    "/sessions/{session_id}/messages",
    response_model=MessageResponse,
    status_code=201,
)
def create_ai_message(
    session_id: int,
    request: CreateMessageRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    try:
        return add_message(
            db=db,
            user_id=current_user.id,
            session_id=session_id,
            role=request.role,
            content=request.content,
            metadata=request.metadata,
        )

    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


# --------------------------------------------------
# GET CONVERSATION MESSAGES
# --------------------------------------------------

@router.get(
    "/sessions/{session_id}/messages",
    response_model=list[MessageResponse],
)
def retrieve_ai_messages(
    session_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    try:
        return get_session_messages(
            db=db,
            user_id=current_user.id,
            session_id=session_id,
        )

    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


# --------------------------------------------------
# GET SESSION EVENTS (RECONNECT SUPPORT)
# --------------------------------------------------

@router.get(
    "/sessions/{session_id}/events",
    response_model=list[EventResponse],
)
def retrieve_ai_events(
    session_id: int,
    after_event_id: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    try:
        return get_session_events(
            db=db,
            user_id=current_user.id,
            session_id=session_id,
            after_event_id=after_event_id,
            limit=limit,
        )

    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


class CreateEventRequest(BaseModel):
    event_type: str = Field(min_length=1, max_length=100)
    payload: dict | None = None


@router.post(
    "/sessions/{session_id}/events",
    response_model=EventResponse,
    status_code=201,
)
def create_ai_event(
    session_id: int,
    request: CreateEventRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    try:
        return add_event(
            db=db,
            user_id=current_user.id,
            session_id=session_id,
            event_type=request.event_type,
            payload=request.payload,
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


# --------------------------------------------------
# GENERATE WEBSITE FOR AN EXISTING AI SESSION
# --------------------------------------------------

@router.post("/sessions/{session_id}/generate")
def generate_session_website(
    session_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
):
    session = get_session(
        db=db,
        user_id=current_user.id,
        session_id=session_id,
    )
    if not session:
        raise HTTPException(status_code=404, detail="AI website session not found")

    # Validate business context before charging credits.
    context_result = build_business_context(
        db=db,
        user_id=current_user.id,
        business_id=session.business_id,
    )
    if not context_result:
        raise HTTPException(status_code=404, detail="Business not found")

    # Frontend should reuse this key only when retrying the same HTTP request.
    request_key = idempotency_key or str(uuid4())
    reference_id = f"website-generation:{session_id}:{request_key}"
    if len(reference_id) > 150:
        raise HTTPException(status_code=400, detail="Idempotency-Key is too long")

    deduction = deduct_generation_credits(
        db=db,
        user_id=current_user.id,
        reference_id=reference_id,
    )
    if deduction.get("already_processed"):
        raise HTTPException(
            status_code=409,
            detail=(
                "This generation request was already charged. Check the session "
                "status before retrying, or use a new Idempotency-Key for a new attempt."
            ),
        )

    try:
        initial_state = {
            "user_id": current_user.id,
            "business_id": session.business_id,
            **context_result,
            "generation_status": "initialized",
            "retry_count": 0,
            "validation_errors": [],
        }
        result = run_session_website_generation(
            db=db,
            user_id=current_user.id,
            session_id=session_id,
            initial_state=initial_state,
        )

        if result.get("generation_status") != "completed":
            raise RuntimeError("Website generation did not complete successfully")

        return {
            "success": True,
            "session_id": session_id,
            "business_id": session.business_id,
            "generation_status": result.get("generation_status"),
            "business_analysis": result.get("business_analysis"),
            "website_plan": result.get("website_plan"),
            "generated_content": result.get("generated_content"),
            "validation_errors": result.get("validation_errors", []),
            "credits_deducted": deduction.get("credits_deducted", 10),
            "wallet": get_wallet_balance(db, current_user.id),
        }

    except Exception as exc:
        db.rollback()
        try:
            refund = refund_generation_credits(
                db=db,
                user_id=current_user.id,
                reference_id=reference_id,
            )
        except Exception as refund_exc:
            print(f"CRITICAL: credit refund failed for {reference_id}: {refund_exc}")
            raise HTTPException(
                status_code=500,
                detail=(
                    "Session generation failed; automatic credit refund could not "
                    "be confirmed. Please contact support."
                ),
            ) from exc

        if isinstance(exc, HTTPException):
            raise exc
        if isinstance(exc, ValueError):
            raise HTTPException(
                status_code=422,
                detail={
                    "message": str(exc),
                    "credits_refunded": True,
                    "wallet": refund,
                },
            ) from exc
        raise HTTPException(
            status_code=500,
            detail={
                "message": "Session website generation failed. Credits were refunded.",
                "credits_refunded": True,
                "wallet": refund,
            },
        ) from exc



# --------------------------------------------------
# WEBSOCKET AUTHENTICATION AND LIVE CONNECTION
# --------------------------------------------------

@router.websocket("/sessions/{session_id}/ws")
async def website_builder_websocket(
    websocket: WebSocket,
    session_id: int,
):
    # Accept the WebSocket connection.
    await websocket.accept()

    db = SessionLocal()
    is_connected = False

    try:
        # ------------------------------------------
        # 1. RECEIVE AUTHENTICATION MESSAGE
        # ------------------------------------------

        auth_message = await websocket.receive_json()

        if auth_message.get("type") != "auth":
            await websocket.close(
                code=4401,
                reason="Authentication required",
            )
            return

        token = auth_message.get("token")

        if not token:
            await websocket.close(
                code=4401,
                reason="Access token missing",
            )
            return

        # ------------------------------------------
        # 2. VALIDATE JWT TOKEN
        # ------------------------------------------

        secret = os.getenv("JWT_SECRET")

        if not secret:
            raise RuntimeError("JWT_SECRET is not configured")

        payload = jwt.decode(
            token,
            secret,
            algorithms=[
                os.getenv("JWT_ALGORITHM", "HS256")
            ],
            options={
                "require": ["sub", "exp", "sid", "typ"]
            },
        )

        if payload.get("typ") != "access":
            await websocket.close(
                code=4401,
                reason="Invalid access token",
            )
            return

        user_id = int(payload["sub"])
        auth_session_id = str(payload["sid"])

        # ------------------------------------------
        # 3. VERIFY AUTHENTICATION SESSION
        # ------------------------------------------

        auth_session = (
            db.query(AuthSession)
            .filter(
                AuthSession.id == auth_session_id,
                AuthSession.user_id == user_id,
                AuthSession.revoked_at.is_(None),
                AuthSession.expires_at > datetime.now(timezone.utc),
            )
            .first()
        )

        if not auth_session:
            await websocket.close(
                code=4401,
                reason="Session expired or revoked",
            )
            return

        # ------------------------------------------
        # 4. VERIFY USER
        # ------------------------------------------

        user = (
            db.query(User)
            .filter(User.id == user_id)
            .first()
        )

        if not user:
            await websocket.close(
                code=4401,
                reason="User not found",
            )
            return

        # ------------------------------------------
        # 5. VERIFY AI SESSION OWNERSHIP
        # ------------------------------------------

        ai_session = (
            db.query(AIWebsiteSession)
            .filter(
                AIWebsiteSession.id == session_id,
                AIWebsiteSession.user_id == user_id,
            )
            .first()
        )

        if not ai_session:
            await websocket.close(
                code=4404,
                reason="AI website session not found",
            )
            return

        # ------------------------------------------
        # 6. REGISTER AUTHENTICATED CONNECTION
        # ------------------------------------------

        await website_builder_manager.connect(
            websocket,
            session_id,
        )

        is_connected = True

        # Tell React that connection is ready.
        await websocket.send_json({
            "type": "connected",
            "message": "WebSocket connected successfully",
            "session_id": session_id,
        })

        # ------------------------------------------
        # 7. KEEP CONNECTION ALIVE
        # ------------------------------------------

        while True:

            message = await websocket.receive_json()

            if message.get("type") == "ping":

                await websocket.send_json({
                    "type": "pong",
                    "session_id": session_id,
                })

            else:

                await websocket.send_json({
                    "type": "error",
                    "message": "Unsupported message type",
                })

    except jwt.InvalidTokenError:

        await websocket.close(
            code=4401,
            reason="Invalid or expired access token",
        )

    except (KeyError, ValueError, TypeError):

        await websocket.close(
            code=4401,
            reason="Invalid authentication data",
        )

    except WebSocketDisconnect:

        print(
            f"WebSocket disconnected: session {session_id}"
        )

    except Exception as exc:

        print(f"WebSocket error: {str(exc)}")

        try:
            await websocket.close(
                code=1011,
                reason="WebSocket server error",
            )
        except Exception:
            pass

    finally:

        # ------------------------------------------
        # 8. REMOVE CONNECTION WHEN DISCONNECTED
        # ------------------------------------------

        if is_connected:
            website_builder_manager.disconnect(
                websocket,
                session_id,
            )

        db.close()
