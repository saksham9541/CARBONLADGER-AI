"""phase10_audit_reports_narrative_voice_summary

Revision ID: b3e7f1c2d904
Revises: 9e4b1c8d3a21
Create Date: 2026-12-02 16:20:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "b3e7f1c2d904"
down_revision: Union[str, None] = "9e4b1c8d3a21"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    json_type = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")

    # 1. report_snapshots
    op.create_table(
        "report_snapshots",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("period_id", sa.Uuid(), nullable=False),
        sa.Column("worksheet_version_id", sa.Uuid(), nullable=True),
        sa.Column("calculation_run_id", sa.Uuid(), nullable=True),
        sa.Column("methodology_version", sa.String(length=80), nullable=False),
        sa.Column("snapshot_hash", sa.String(length=64), nullable=False),
        sa.Column("snapshot_data", json_type, nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["org_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["period_id"], ["reporting_periods.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["worksheet_version_id"], ["worksheet_versions.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["calculation_run_id"], ["calculation_runs.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["created_by"], ["user_profiles.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_report_snapshots_org_id", "report_snapshots", ["org_id"])
    op.create_index("ix_report_snapshots_period_id", "report_snapshots", ["period_id"])
    op.create_index("ix_report_snapshots_hash", "report_snapshots", ["snapshot_hash"])
    op.create_index(
        "ix_report_snapshots_org_period",
        "report_snapshots",
        ["org_id", "period_id", "created_at"],
    )

    # 2. Extend reports table
    with op.batch_alter_table("reports", schema=None) as batch_op:
        batch_op.add_column(sa.Column("calculation_run_id", sa.Uuid(), nullable=True))
        batch_op.add_column(sa.Column("snapshot_id", sa.Uuid(), nullable=True))
        batch_op.add_column(sa.Column("report_version", sa.Integer(), nullable=False, server_default="1"))
        batch_op.add_column(sa.Column("workflow_status", sa.String(length=50), nullable=False, server_default="DRAFT"))
        batch_op.add_column(sa.Column("generation_status", sa.String(length=40), nullable=False, server_default="COMPLETED"))
        batch_op.add_column(sa.Column("is_draft_label", sa.Boolean(), nullable=False, server_default=sa.text("true")))
        batch_op.add_column(sa.Column("is_stale", sa.Boolean(), nullable=False, server_default=sa.text("false")))
        batch_op.add_column(sa.Column("stale_reason", sa.Text(), nullable=True))
        batch_op.add_column(sa.Column("error_message", sa.Text(), nullable=True))
        batch_op.add_column(sa.Column("total_emissions_t_co2e", sa.Numeric(precision=18, scale=6), nullable=True))
        batch_op.add_column(sa.Column("finalized_at", sa.DateTime(timezone=True), nullable=True))
        batch_op.create_foreign_key(
            "fk_reports_calculation_run_id",
            "calculation_runs",
            ["calculation_run_id"],
            ["id"],
            ondelete="SET NULL",
        )
        batch_op.create_foreign_key(
            "fk_reports_snapshot_id",
            "report_snapshots",
            ["snapshot_id"],
            ["id"],
            ondelete="SET NULL",
        )
        batch_op.create_index(
            "ix_reports_org_period_ver",
            ["org_id", "period_id", "report_version"],
        )

    # 3. report_artifacts
    op.create_table(
        "report_artifacts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("report_id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("period_id", sa.Uuid(), nullable=False),
        sa.Column("snapshot_id", sa.Uuid(), nullable=False),
        sa.Column("report_version", sa.Integer(), nullable=False),
        sa.Column("file_type", sa.String(length=20), nullable=False),
        sa.Column("file_name", sa.String(length=255), nullable=False),
        sa.Column("storage_path", sa.String(length=500), nullable=False),
        sa.Column("mime_type", sa.String(length=120), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("file_checksum", sa.String(length=64), nullable=False),
        sa.Column("approval_status", sa.String(length=50), nullable=False),
        sa.Column("generated_by", sa.Uuid(), nullable=True),
        sa.Column("generated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["report_id"], ["reports.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["org_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["period_id"], ["reporting_periods.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["snapshot_id"], ["report_snapshots.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["generated_by"], ["user_profiles.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("report_id", "file_type", name="uq_report_artifact_type"),
    )
    op.create_index("ix_report_artifacts_report_id", "report_artifacts", ["report_id"])
    op.create_index("ix_report_artifacts_org_id", "report_artifacts", ["org_id"])
    op.create_index("ix_report_artifacts_org_report", "report_artifacts", ["org_id", "report_id"])

    # 4. report_narratives
    op.create_table(
        "report_narratives",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("report_id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("snapshot_id", sa.Uuid(), nullable=False),
        sa.Column("report_version", sa.Integer(), nullable=False),
        sa.Column("source_type", sa.String(length=30), nullable=False, server_default="NEXUS_AI"),
        sa.Column("provider", sa.String(length=60), nullable=True),
        sa.Column("model_used", sa.String(length=120), nullable=True),
        sa.Column("validation_passed", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("validation_issues", json_type, nullable=True),
        sa.Column("sections_json", json_type, nullable=False),
        sa.Column("citations_json", json_type, nullable=False),
        sa.Column("full_text", sa.Text(), nullable=False),
        sa.Column("generated_by", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["report_id"], ["reports.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["org_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["snapshot_id"], ["report_snapshots.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["generated_by"], ["user_profiles.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_report_narratives_report_id", "report_narratives", ["report_id"])
    op.create_index("ix_report_narratives_org_id", "report_narratives", ["org_id"])
    op.create_index(
        "ix_report_narratives_report_created",
        "report_narratives",
        ["report_id", "created_at"],
    )

    # 5. report_voice_summaries
    op.create_table(
        "report_voice_summaries",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("report_id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("narrative_id", sa.Uuid(), nullable=True),
        sa.Column("report_version", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=40), nullable=False, server_default="COMPLETED"),
        sa.Column("summary_text", sa.Text(), nullable=False),
        sa.Column("word_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("provider", sa.String(length=60), nullable=False),
        sa.Column("voice_config", json_type, nullable=False),
        sa.Column("audio_storage_path", sa.String(length=500), nullable=True),
        sa.Column("audio_mime_type", sa.String(length=80), nullable=True),
        sa.Column("audio_file_checksum", sa.String(length=64), nullable=True),
        sa.Column("audio_size_bytes", sa.Integer(), nullable=True),
        sa.Column("actual_duration_seconds", sa.Float(), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("generated_by", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["report_id"], ["reports.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["org_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["narrative_id"], ["report_narratives.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["generated_by"], ["user_profiles.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_report_voice_summaries_report_id", "report_voice_summaries", ["report_id"])
    op.create_index("ix_report_voice_summaries_org_id", "report_voice_summaries", ["org_id"])
    op.create_index(
        "ix_report_voice_summaries_report_created",
        "report_voice_summaries",
        ["report_id", "created_at"],
    )


def downgrade() -> None:
    op.drop_table("report_voice_summaries")
    op.drop_table("report_narratives")
    op.drop_table("report_artifacts")

    with op.batch_alter_table("reports", schema=None) as batch_op:
        batch_op.drop_index("ix_reports_org_period_ver")
        batch_op.drop_constraint("fk_reports_snapshot_id", type_="foreignkey")
        batch_op.drop_constraint("fk_reports_calculation_run_id", type_="foreignkey")
        batch_op.drop_column("finalized_at")
        batch_op.drop_column("total_emissions_t_co2e")
        batch_op.drop_column("error_message")
        batch_op.drop_column("stale_reason")
        batch_op.drop_column("is_stale")
        batch_op.drop_column("is_draft_label")
        batch_op.drop_column("generation_status")
        batch_op.drop_column("workflow_status")
        batch_op.drop_column("report_version")
        batch_op.drop_column("snapshot_id")
        batch_op.drop_column("calculation_run_id")

    op.drop_table("report_snapshots")
