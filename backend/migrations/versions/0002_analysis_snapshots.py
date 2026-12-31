"""Phase 2: immutable analysis snapshots.

Revision ID: 0002
Revises: 0001
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "analysis_snapshots",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("instrument_id", sa.Integer(), nullable=False),
        sa.Column("source", sa.String(length=60), nullable=False),
        sa.Column("kind", sa.String(length=20), nullable=False),
        sa.Column("as_of", sa.DateTime(timezone=True), nullable=False),
        sa.Column("engine_version", sa.String(length=20), nullable=False),
        sa.Column("params", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("params_hash", sa.String(length=64), nullable=False),
        sa.Column("input_fingerprint", sa.String(length=64), nullable=False),
        sa.Column("result", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("result_hash", sa.String(length=64), nullable=False),
        sa.Column("note", sa.String(length=200), nullable=True),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["instrument_id"],
            ["instruments.id"],
            name=op.f("fk_analysis_snapshots_instrument_id_instruments"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_analysis_snapshots")),
    )
    op.create_index(
        "ix_analysis_snapshots_instrument_as_of",
        "analysis_snapshots",
        ["instrument_id", "as_of"],
        unique=False,
    )
    op.execute(
        """
        CREATE FUNCTION analysis_snapshots_reject_update() RETURNS trigger AS $$
        BEGIN
            RAISE EXCEPTION 'analysis_snapshots rows are immutable (% rejected)', TG_OP
                USING ERRCODE = 'insufficient_privilege';
        END;
        $$ LANGUAGE plpgsql;
        """
    )
    op.execute(
        "CREATE TRIGGER analysis_snapshots_no_update BEFORE UPDATE ON analysis_snapshots "
        "FOR EACH ROW EXECUTE FUNCTION analysis_snapshots_reject_update();"
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS analysis_snapshots_no_update ON analysis_snapshots")
    op.execute("DROP FUNCTION IF EXISTS analysis_snapshots_reject_update()")
    op.drop_index("ix_analysis_snapshots_instrument_as_of", table_name="analysis_snapshots")
    op.drop_table("analysis_snapshots")
