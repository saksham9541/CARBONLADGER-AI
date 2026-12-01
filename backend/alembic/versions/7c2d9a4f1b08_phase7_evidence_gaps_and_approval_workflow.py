"""phase7_evidence_gaps_and_approval_workflow

Revision ID: 7c2d9a4f1b08
Revises: 4a9c8e21b7d3
Create Date: 2026-12-01 23:58:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "7c2d9a4f1b08"
down_revision: Union[str, None] = "4a9c8e21b7d3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    json_type = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")

    # 1. Extend reporting_periods with configurable coverage rules
    with op.batch_alter_table("reporting_periods") as batch_op:
        batch_op.add_column(sa.Column("coverage_config", json_type, nullable=True))

    # 2. Extend worksheet_versions with Phase 7 approval workflow & snapshot fields
    with op.batch_alter_table("worksheet_versions") as batch_op:
        batch_op.add_column(
            sa.Column("workflow_status", sa.String(length=50), nullable=False, server_default="DRAFT")
        )
        batch_op.add_column(sa.Column("calculation_run_id", sa.Uuid(), nullable=True))
        batch_op.add_column(
            sa.Column("is_stale", sa.Boolean(), nullable=False, server_default=sa.text("false"))
        )
        batch_op.add_column(sa.Column("stale_reason", sa.Text(), nullable=True))
        batch_op.add_column(
            sa.Column(
                "enforce_separation_of_duties",
                sa.Boolean(),
                nullable=False,
                server_default=sa.text("true"),
            )
        )
        batch_op.add_column(sa.Column("submitted_by", sa.Uuid(), nullable=True))
        batch_op.add_column(sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=True))
        batch_op.add_column(sa.Column("approved_by", sa.Uuid(), nullable=True))
        batch_op.add_column(sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True))
        batch_op.add_column(sa.Column("finalized_by", sa.Uuid(), nullable=True))
        batch_op.add_column(sa.Column("finalized_at", sa.DateTime(timezone=True), nullable=True))
        batch_op.add_column(sa.Column("snapshot_data", json_type, nullable=True))

        batch_op.create_foreign_key(
            "fk_worksheet_versions_calc_run",
            "calculation_runs",
            ["calculation_run_id"],
            ["id"],
            ondelete="SET NULL",
        )
        batch_op.create_foreign_key(
            "fk_worksheet_versions_submitted_by",
            "user_profiles",
            ["submitted_by"],
            ["id"],
            ondelete="SET NULL",
        )
        batch_op.create_foreign_key(
            "fk_worksheet_versions_approved_by",
            "user_profiles",
            ["approved_by"],
            ["id"],
            ondelete="SET NULL",
        )
        batch_op.create_foreign_key(
            "fk_worksheet_versions_finalized_by",
            "user_profiles",
            ["finalized_by"],
            ["id"],
            ondelete="SET NULL",
        )
        batch_op.create_index(
            "ix_worksheet_versions_calc_run", ["calculation_run_id"]
        )
        batch_op.create_index(
            "ix_worksheet_versions_workflow", ["org_id", "period_id", "workflow_status"]
        )

    # 3. Create evidence_gaps
    op.create_table(
        "evidence_gaps",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("reporting_period_id", sa.Uuid(), nullable=False),
        sa.Column("issue_type", sa.String(length=60), nullable=False),
        sa.Column("severity", sa.String(length=20), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("affected_activity_id", sa.Uuid(), nullable=True),
        sa.Column("affected_evidence_id", sa.Uuid(), nullable=True),
        sa.Column("affected_calculation_id", sa.Uuid(), nullable=True),
        sa.Column("recommended_action", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=40), nullable=False, server_default="OPEN"),
        sa.Column("resolution_note", sa.Text(), nullable=True),
        sa.Column("resolved_by", sa.Uuid(), nullable=True),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("fingerprint", sa.String(length=160), nullable=True),
        sa.Column("details", json_type, nullable=True),
        sa.Column("detected_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["org_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["reporting_period_id"], ["reporting_periods.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["affected_activity_id"], ["activity_records.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["affected_evidence_id"], ["evidence_files.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["affected_calculation_id"], ["calculation_results.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["resolved_by"], ["user_profiles.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_evidence_gaps_org_id", "evidence_gaps", ["org_id"])
    op.create_index("ix_evidence_gaps_reporting_period_id", "evidence_gaps", ["reporting_period_id"])
    op.create_index("ix_evidence_gaps_issue_type", "evidence_gaps", ["issue_type"])
    op.create_index("ix_evidence_gaps_severity", "evidence_gaps", ["severity"])
    op.create_index("ix_evidence_gaps_affected_activity_id", "evidence_gaps", ["affected_activity_id"])
    op.create_index("ix_evidence_gaps_affected_evidence_id", "evidence_gaps", ["affected_evidence_id"])
    op.create_index("ix_evidence_gaps_affected_calculation_id", "evidence_gaps", ["affected_calculation_id"])
    op.create_index("ix_evidence_gaps_status", "evidence_gaps", ["status"])
    op.create_index(
        "ix_evidence_gaps_period_status",
        "evidence_gaps",
        ["org_id", "reporting_period_id", "status"],
    )
    op.create_index(
        "ix_evidence_gaps_fingerprint",
        "evidence_gaps",
        ["org_id", "reporting_period_id", "fingerprint"],
    )

    # 4. Create gap_resolutions
    op.create_table(
        "gap_resolutions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("gap_id", sa.Uuid(), nullable=False),
        sa.Column("action", sa.String(length=50), nullable=False),
        sa.Column("previous_status", sa.String(length=40), nullable=False),
        sa.Column("new_status", sa.String(length=40), nullable=False),
        sa.Column("resolution_note", sa.Text(), nullable=False),
        sa.Column("evidence_file_id", sa.Uuid(), nullable=True),
        sa.Column("actor_id", sa.Uuid(), nullable=True),
        sa.Column("actor_role", sa.String(length=50), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["org_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["gap_id"], ["evidence_gaps.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["evidence_file_id"], ["evidence_files.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["actor_id"], ["user_profiles.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_gap_resolutions_org_id", "gap_resolutions", ["org_id"])
    op.create_index("ix_gap_resolutions_gap_id", "gap_resolutions", ["gap_id"])
    op.create_index("ix_gap_resolutions_gap_created", "gap_resolutions", ["gap_id", "created_at"])

    # 5. Create approval_requests
    op.create_table(
        "approval_requests",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("reporting_period_id", sa.Uuid(), nullable=False),
        sa.Column("worksheet_version_id", sa.Uuid(), nullable=False),
        sa.Column("submitted_by", sa.Uuid(), nullable=True),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("assigned_auditor_id", sa.Uuid(), nullable=True),
        sa.Column("status", sa.String(length=50), nullable=False, server_default="SUBMITTED"),
        sa.Column("submission_note", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["org_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["reporting_period_id"], ["reporting_periods.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["worksheet_version_id"], ["worksheet_versions.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["submitted_by"], ["user_profiles.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["assigned_auditor_id"], ["user_profiles.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_approval_requests_org_id", "approval_requests", ["org_id"])
    op.create_index("ix_approval_requests_reporting_period_id", "approval_requests", ["reporting_period_id"])
    op.create_index("ix_approval_requests_worksheet_version_id", "approval_requests", ["worksheet_version_id"])
    op.create_index(
        "ix_approval_requests_period_ws",
        "approval_requests",
        ["org_id", "reporting_period_id", "worksheet_version_id"],
    )

    # 6. Create approval_decisions
    op.create_table(
        "approval_decisions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("approval_request_id", sa.Uuid(), nullable=False),
        sa.Column("worksheet_version_id", sa.Uuid(), nullable=False),
        sa.Column("actor_id", sa.Uuid(), nullable=True),
        sa.Column("actor_role", sa.String(length=50), nullable=True),
        sa.Column("action", sa.String(length=50), nullable=False),
        sa.Column("from_status", sa.String(length=50), nullable=False),
        sa.Column("to_status", sa.String(length=50), nullable=False),
        sa.Column("comment", sa.Text(), nullable=True),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("blocking_gaps_checked", json_type, nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["org_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["approval_request_id"], ["approval_requests.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["worksheet_version_id"], ["worksheet_versions.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["actor_id"], ["user_profiles.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_approval_decisions_org_id", "approval_decisions", ["org_id"])
    op.create_index("ix_approval_decisions_approval_request_id", "approval_decisions", ["approval_request_id"])
    op.create_index("ix_approval_decisions_worksheet_version_id", "approval_decisions", ["worksheet_version_id"])
    op.create_index(
        "ix_approval_decisions_ws_created",
        "approval_decisions",
        ["worksheet_version_id", "created_at"],
    )

    # 7. Create workflow_events
    op.create_table(
        "workflow_events",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("reporting_period_id", sa.Uuid(), nullable=True),
        sa.Column("worksheet_version_id", sa.Uuid(), nullable=True),
        sa.Column("gap_id", sa.Uuid(), nullable=True),
        sa.Column("actor_id", sa.Uuid(), nullable=True),
        sa.Column("actor_role", sa.String(length=50), nullable=True),
        sa.Column("event_type", sa.String(length=80), nullable=False),
        sa.Column("from_status", sa.String(length=50), nullable=True),
        sa.Column("to_status", sa.String(length=50), nullable=True),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("metadata_json", json_type, nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["org_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["reporting_period_id"], ["reporting_periods.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["worksheet_version_id"], ["worksheet_versions.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["gap_id"], ["evidence_gaps.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["actor_id"], ["user_profiles.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_workflow_events_org_id", "workflow_events", ["org_id"])
    op.create_index("ix_workflow_events_reporting_period_id", "workflow_events", ["reporting_period_id"])
    op.create_index("ix_workflow_events_worksheet_version_id", "workflow_events", ["worksheet_version_id"])
    op.create_index("ix_workflow_events_gap_id", "workflow_events", ["gap_id"])
    op.create_index("ix_workflow_events_event_type", "workflow_events", ["event_type"])
    op.create_index(
        "ix_workflow_events_period_created",
        "workflow_events",
        ["org_id", "reporting_period_id", "created_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_workflow_events_period_created", table_name="workflow_events")
    op.drop_index("ix_workflow_events_event_type", table_name="workflow_events")
    op.drop_index("ix_workflow_events_gap_id", table_name="workflow_events")
    op.drop_index("ix_workflow_events_worksheet_version_id", table_name="workflow_events")
    op.drop_index("ix_workflow_events_reporting_period_id", table_name="workflow_events")
    op.drop_index("ix_workflow_events_org_id", table_name="workflow_events")
    op.drop_table("workflow_events")

    op.drop_index("ix_approval_decisions_ws_created", table_name="approval_decisions")
    op.drop_index("ix_approval_decisions_worksheet_version_id", table_name="approval_decisions")
    op.drop_index("ix_approval_decisions_approval_request_id", table_name="approval_decisions")
    op.drop_index("ix_approval_decisions_org_id", table_name="approval_decisions")
    op.drop_table("approval_decisions")

    op.drop_index("ix_approval_requests_period_ws", table_name="approval_requests")
    op.drop_index("ix_approval_requests_worksheet_version_id", table_name="approval_requests")
    op.drop_index("ix_approval_requests_reporting_period_id", table_name="approval_requests")
    op.drop_index("ix_approval_requests_org_id", table_name="approval_requests")
    op.drop_table("approval_requests")

    op.drop_index("ix_gap_resolutions_gap_created", table_name="gap_resolutions")
    op.drop_index("ix_gap_resolutions_gap_id", table_name="gap_resolutions")
    op.drop_index("ix_gap_resolutions_org_id", table_name="gap_resolutions")
    op.drop_table("gap_resolutions")

    op.drop_index("ix_evidence_gaps_fingerprint", table_name="evidence_gaps")
    op.drop_index("ix_evidence_gaps_period_status", table_name="evidence_gaps")
    op.drop_index("ix_evidence_gaps_status", table_name="evidence_gaps")
    op.drop_index("ix_evidence_gaps_affected_calculation_id", table_name="evidence_gaps")
    op.drop_index("ix_evidence_gaps_affected_evidence_id", table_name="evidence_gaps")
    op.drop_index("ix_evidence_gaps_affected_activity_id", table_name="evidence_gaps")
    op.drop_index("ix_evidence_gaps_severity", table_name="evidence_gaps")
    op.drop_index("ix_evidence_gaps_issue_type", table_name="evidence_gaps")
    op.drop_index("ix_evidence_gaps_reporting_period_id", table_name="evidence_gaps")
    op.drop_index("ix_evidence_gaps_org_id", table_name="evidence_gaps")
    op.drop_table("evidence_gaps")

    with op.batch_alter_table("worksheet_versions") as batch_op:
        batch_op.drop_index("ix_worksheet_versions_workflow")
        batch_op.drop_index("ix_worksheet_versions_calc_run")
        batch_op.drop_constraint("fk_worksheet_versions_finalized_by", type_="foreignkey")
        batch_op.drop_constraint("fk_worksheet_versions_approved_by", type_="foreignkey")
        batch_op.drop_constraint("fk_worksheet_versions_submitted_by", type_="foreignkey")
        batch_op.drop_constraint("fk_worksheet_versions_calc_run", type_="foreignkey")
        batch_op.drop_column("snapshot_data")
        batch_op.drop_column("finalized_at")
        batch_op.drop_column("finalized_by")
        batch_op.drop_column("approved_at")
        batch_op.drop_column("approved_by")
        batch_op.drop_column("submitted_at")
        batch_op.drop_column("submitted_by")
        batch_op.drop_column("enforce_separation_of_duties")
        batch_op.drop_column("stale_reason")
        batch_op.drop_column("is_stale")
        batch_op.drop_column("calculation_run_id")
        batch_op.drop_column("workflow_status")

    with op.batch_alter_table("reporting_periods") as batch_op:
        batch_op.drop_column("coverage_config")
