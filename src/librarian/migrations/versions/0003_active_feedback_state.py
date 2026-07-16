"""add active user feedback state

Revision ID: 0003
Revises: 0002
Create Date: 2026-07-16
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003"
down_revision: str | Sequence[str] | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "recommendation_sources",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("recommendation_id", sa.Integer(), nullable=False),
        sa.Column("seed_library_item_id", sa.Integer(), nullable=False),
        sa.Column("source_type", sa.String(length=32), nullable=False),
        sa.Column("source_rank", sa.Integer(), nullable=False),
        sa.Column("source_score", sa.Float(), nullable=False),
        sa.ForeignKeyConstraint(["recommendation_id"], ["recommendations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["seed_library_item_id"], ["library_items.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "recommendation_id",
            "seed_library_item_id",
            "source_type",
            name="uq_recommendation_seed_source",
        ),
    )
    op.create_index(
        "ix_recommendation_sources_recommendation_id",
        "recommendation_sources",
        ["recommendation_id"],
    )
    op.create_index(
        "ix_recommendation_sources_seed_library_item_id",
        "recommendation_sources",
        ["seed_library_item_id"],
    )
    op.create_index(
        "ix_recommendation_sources_source_type",
        "recommendation_sources",
        ["source_type"],
    )
    # Existing runs cannot be reconstructed historically; preserve the current
    # candidate-source state as the best available immutable snapshot.
    op.execute(
        sa.text(
            """
            INSERT INTO recommendation_sources
                (recommendation_id, seed_library_item_id, source_type, source_rank, source_score)
            SELECT recommendations.id, candidate_sources.seed_library_item_id,
                   candidate_sources.source_type, candidate_sources.source_rank,
                   candidate_sources.source_score
            FROM recommendations
            JOIN candidate_sources
              ON candidate_sources.candidate_id = recommendations.candidate_id
            """
        )
    )
    # Add lifecycle fields before reconciling legacy append-only feedback rows.
    with op.batch_alter_table("user_feedback", schema=None) as batch_operation:
        batch_operation.add_column(
            sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.true())
        )
        batch_operation.add_column(
            sa.Column(
                "updated_at",
                sa.DateTime(timezone=True),
                nullable=False,
                server_default=sa.func.current_timestamp(),
            )
        )

    # Preserve feedback history while making the newest candidate action current.
    op.execute(
        sa.text(
            """
            UPDATE user_feedback
            SET active = 0
            WHERE candidate_id IS NOT NULL
              AND id NOT IN (
                  SELECT newest_feedback.id
                  FROM user_feedback AS newest_feedback
                  WHERE newest_feedback.candidate_id IS NOT NULL
                    AND newest_feedback.id = (
                        SELECT comparison_feedback.id
                        FROM user_feedback AS comparison_feedback
                        WHERE comparison_feedback.candidate_id = newest_feedback.candidate_id
                        ORDER BY comparison_feedback.created_at DESC, comparison_feedback.id DESC
                        LIMIT 1
                    )
              )
            """
        )
    )
    op.create_index(
        "ix_user_feedback_active",
        "user_feedback",
        ["active"],
        unique=False,
    )
    op.create_index(
        "uq_user_feedback_active_candidate",
        "user_feedback",
        ["candidate_id"],
        unique=True,
        sqlite_where=sa.text("candidate_id IS NOT NULL AND active = 1"),
    )


def downgrade() -> None:
    # Return to the legacy append-only shape while retaining all feedback rows.
    op.drop_index("uq_user_feedback_active_candidate", table_name="user_feedback")
    op.drop_index("ix_user_feedback_active", table_name="user_feedback")
    with op.batch_alter_table("user_feedback", schema=None) as batch_operation:
        batch_operation.drop_column("updated_at")
        batch_operation.drop_column("active")
    op.drop_index("ix_recommendation_sources_source_type", table_name="recommendation_sources")
    op.drop_index(
        "ix_recommendation_sources_seed_library_item_id",
        table_name="recommendation_sources",
    )
    op.drop_index(
        "ix_recommendation_sources_recommendation_id",
        table_name="recommendation_sources",
    )
    op.drop_table("recommendation_sources")
