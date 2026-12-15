
from typing import Any

from sqlalchemy.orm import Session

from ai.website_builder.graph.workflow import website_builder_graph

from ai.website_builder.services.event_service import add_event

from ai.website_builder.services.session_service import (
    update_session_status,
    save_website_json,
)

from ai.website_builder.services.websocket_manager import (
    website_builder_manager,
)


def persist_and_broadcast_event(
    db: Session,
    user_id: int,
    session_id: int,
    event_type: str,
    payload: dict[str, Any],
) -> None:
    """
    Save an event in PostgreSQL and broadcast it
    to currently connected WebSocket clients.
    """

    # 1. Persist event in the database.
    event = add_event(
        db=db,
        user_id=user_id,
        session_id=session_id,
        event_type=event_type,
        payload=payload,
    )

    # 2. Build the message using the persisted event.
    message = {
        "type": event.event_type,
        "session_id": event.session_id,
        "event_id": event.id,
        "data": event.payload or {},
        "created_at": (
            event.created_at.isoformat()
            if event.created_at
            else None
        ),
    }

    # 3. Broadcast without allowing WebSocket errors
    #    to interrupt website generation.
    website_builder_manager.publish_from_sync(
        session_id=session_id,
        message=message,
    )


def run_session_website_generation(
    db: Session,
    user_id: int,
    session_id: int,
    initial_state: dict[str, Any],
) -> dict[str, Any]:
    """
    Execute LangGraph, persist workflow events,
    and broadcast progress through WebSocket.
    """

    result_state = dict(initial_state)

    try:
        # ------------------------------------------
        # GENERATION STARTED
        # ------------------------------------------

        update_session_status(
            db=db,
            user_id=user_id,
            session_id=session_id,
            status="running",
            current_step="business_analysis",
        )

        persist_and_broadcast_event(
            db=db,
            user_id=user_id,
            session_id=session_id,
            event_type="generation_started",
            payload={
                "message": "AI website generation started",
                "step": "business_analysis",
            },
        )

        # ------------------------------------------
        # LANGGRAPH EXECUTION
        # ------------------------------------------

        for update in website_builder_graph.stream(
            initial_state,
            stream_mode="updates",
        ):
            for node_name, node_output in update.items():

                # Accumulate node outputs.
                if isinstance(node_output, dict):
                    result_state.update(node_output)

                # Update current workflow step.
                update_session_status(
                    db=db,
                    user_id=user_id,
                    session_id=session_id,
                    status="running",
                    current_step=node_name,
                )

                # Persist and broadcast node completion.
                persist_and_broadcast_event(
                    db=db,
                    user_id=user_id,
                    session_id=session_id,
                    event_type="step_completed",
                    payload={
                        "step": node_name,
                        "message": f"{node_name} completed",
                        "output_fields": (
                            list(node_output.keys())
                            if isinstance(node_output, dict)
                            else []
                        ),
                    },
                )

        # ------------------------------------------
        # VALIDATE FINAL OUTPUT
        # ------------------------------------------

        generated_content = result_state.get(
            "generated_content"
        )

        if not isinstance(generated_content, dict):
            raise ValueError(
                "Website generation did not produce valid website content."
            )

        # ------------------------------------------
        # SAVE WEBSITE JSON
        # ------------------------------------------

        save_website_json(
            db=db,
            user_id=user_id,
            session_id=session_id,
            website_json=generated_content,
        )

        # ------------------------------------------
        # GENERATION COMPLETED
        # ------------------------------------------

        persist_and_broadcast_event(
            db=db,
            user_id=user_id,
            session_id=session_id,
            event_type="generation_completed",
            payload={
                "message": "AI website generation completed successfully",
                "step": "completed",
            },
        )

        result_state["generation_status"] = "completed"

        return result_state

    except Exception as exc:

        db.rollback()

        update_session_status(
            db=db,
            user_id=user_id,
            session_id=session_id,
            status="failed",
            current_step="failed",
        )

        persist_and_broadcast_event(
            db=db,
            user_id=user_id,
            session_id=session_id,
            event_type="generation_failed",
            payload={
                "message": "AI website generation failed",
                "error": str(exc)[:500],
            },
        )

        raise
