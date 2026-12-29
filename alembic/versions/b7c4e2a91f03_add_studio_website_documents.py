"""add studio website documents

Revision ID: b7c4e2a91f03
Revises: 665d09f79e3e
Create Date: 2026-12-30 02:10:00
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "b7c4e2a91f03"
down_revision: Union[str, Sequence[str], None] = "665d09f79e3e"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "studio_website_documents",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("business_id", sa.Integer(), sa.ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("schema_version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("draft_studio_data", sa.JSON(), nullable=False),
        sa.Column("draft_revision", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("draft_updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("source_session_id", sa.Integer(), sa.ForeignKey("ai_website_sessions.id", ondelete="SET NULL"), nullable=True),
        sa.Column("generation_id", sa.String(length=64), nullable=True),
        sa.Column("published_studio_data", sa.JSON(), nullable=True),
        sa.Column("published_schema_version", sa.Integer(), nullable=True),
        sa.Column("published_revision", sa.Integer(), nullable=True),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("published_by_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("business_id", name="uq_studio_website_documents_business_id"),
    )
    op.create_index("ix_studio_website_documents_id", "studio_website_documents", ["id"])
    op.create_index("ix_studio_website_documents_business_id", "studio_website_documents", ["business_id"])
    op.create_index("ix_studio_website_documents_user_id", "studio_website_documents", ["user_id"])

    bind = op.get_bind()
    sessions = sa.table(
        "ai_website_sessions",
        sa.column("id", sa.Integer()),
        sa.column("user_id", sa.Integer()),
        sa.column("business_id", sa.Integer()),
        sa.column("status", sa.String()),
        sa.column("website_json", sa.JSON()),
        sa.column("version", sa.Integer()),
        sa.column("updated_at", sa.DateTime(timezone=True)),
    )
    documents = sa.table(
        "studio_website_documents",
        sa.column("business_id", sa.Integer()),
        sa.column("user_id", sa.Integer()),
        sa.column("schema_version", sa.Integer()),
        sa.column("draft_studio_data", sa.JSON()),
        sa.column("draft_revision", sa.Integer()),
        sa.column("draft_updated_at", sa.DateTime(timezone=True)),
        sa.column("source_session_id", sa.Integer()),
        sa.column("generation_id", sa.String()),
    )
    rows = bind.execute(
        sa.select(
            sessions.c.id,
            sessions.c.user_id,
            sessions.c.business_id,
            sessions.c.website_json,
            sessions.c.version,
            sessions.c.updated_at,
        ).where(sessions.c.status == "studio_completed").order_by(sessions.c.id.asc())
    ).mappings()
    latest: dict[int, dict] = {}
    for row in rows:
        payload = row["website_json"]
        if not isinstance(payload, dict) or payload.get("kind") != "prooflynk-studio":
            continue
        studio_data = payload.get("studio_data")
        if not isinstance(studio_data, dict):
            continue
        latest[row["business_id"]] = {
            "business_id": row["business_id"],
            "user_id": row["user_id"],
            "schema_version": 1,
            "draft_studio_data": studio_data,
            "draft_revision": max(row["version"] or 1, 1),
            "draft_updated_at": row["updated_at"],
            "source_session_id": row["id"],
            "generation_id": payload.get("generation_id") if isinstance(payload.get("generation_id"), str) else None,
        }
    if latest:
        bind.execute(documents.insert(), list(latest.values()))


def downgrade() -> None:
    op.drop_index("ix_studio_website_documents_user_id", table_name="studio_website_documents")
    op.drop_index("ix_studio_website_documents_business_id", table_name="studio_website_documents")
    op.drop_index("ix_studio_website_documents_id", table_name="studio_website_documents")
    op.drop_table("studio_website_documents")
