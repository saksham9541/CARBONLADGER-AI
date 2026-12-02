"""phase9_scope_classification_and_carbon_analytics

Revision ID: 9e4b1c8d3a21
Revises: 7c2d9a4f1b08
Create Date: 2026-12-02 15:58:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "9e4b1c8d3a21"
down_revision: Union[str, None] = "7c2d9a4f1b08"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    json_type = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")

    # 1. scope_classification_rules
    op.create_table(
        "scope_classification_rules",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=True),
        sa.Column("rule_code", sa.String(length=100), nullable=False),
        sa.Column("rule_version", sa.String(length=40), nullable=False, server_default="1.0.0"),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("priority", sa.Integer(), nullable=False, server_default="100"),
        sa.Column("activity_type_pattern", sa.String(length=120), nullable=False),
        sa.Column("evidence_type_pattern", sa.String(length=120), nullable=True),
        sa.Column("ownership_control", sa.String(length=80), nullable=True),
        sa.Column("consolidation_approach", sa.String(length=50), nullable=True),
        sa.Column("methodology_pattern", sa.String(length=120), nullable=True),
        sa.Column("target_scope", sa.String(length=30), nullable=False),
        sa.Column("scope3_category_number", sa.Integer(), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["org_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("org_id", "rule_code", "rule_version", name="uq_scope_rule_org_code_ver"),
    )
    op.create_index("ix_scope_classification_rules_org_id", "scope_classification_rules", ["org_id"])
    op.create_index(
        "ix_scope_rules_lookup",
        "scope_classification_rules",
        ["org_id", "is_active", "priority"],
    )

    # 2. reporting_boundary_settings
    op.create_table(
        "reporting_boundary_settings",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("boundary_id", sa.Uuid(), nullable=True),
        sa.Column("reporting_period_id", sa.Uuid(), nullable=True),
        sa.Column("consolidation_approach", sa.String(length=50), nullable=False, server_default="operational_control"),
        sa.Column("include_scope1", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("include_scope2", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("include_scope3", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("equity_share_pct", sa.Numeric(precision=6, scale=3), nullable=False, server_default="100.000"),
        sa.Column("ownership_notes", sa.Text(), nullable=True),
        sa.Column("version", sa.String(length=40), nullable=False, server_default="1.0"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("updated_by", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["org_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["boundary_id"], ["reporting_boundaries.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["reporting_period_id"], ["reporting_periods.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["updated_by"], ["user_profiles.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_reporting_boundary_settings_org_id", "reporting_boundary_settings", ["org_id"])
    op.create_index(
        "ix_reporting_boundary_settings_reporting_period_id",
        "reporting_boundary_settings",
        ["reporting_period_id"],
    )
    op.create_index(
        "ix_boundary_settings_org_period",
        "reporting_boundary_settings",
        ["org_id", "reporting_period_id", "is_active"],
    )

    # 3. scope3_categories
    op.create_table(
        "scope3_categories",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("reporting_period_id", sa.Uuid(), nullable=True),
        sa.Column("category_number", sa.Integer(), nullable=False),
        sa.Column("category_name", sa.String(length=255), nullable=False),
        sa.Column("applicability_status", sa.String(length=40), nullable=False, server_default="NOT_ASSESSED"),
        sa.Column("justification", sa.Text(), nullable=True),
        sa.Column("methodology", sa.String(length=255), nullable=True),
        sa.Column("classification_version", sa.String(length=40), nullable=False, server_default="ghg-scope3-v1.0"),
        sa.Column("updated_by", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["org_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["reporting_period_id"], ["reporting_periods.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["updated_by"], ["user_profiles.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("org_id", "reporting_period_id", "category_number", name="uq_scope3_org_period_cat"),
    )
    op.create_index("ix_scope3_categories_org_id", "scope3_categories", ["org_id"])
    op.create_index("ix_scope3_categories_reporting_period_id", "scope3_categories", ["reporting_period_id"])
    op.create_index(
        "ix_scope3_cat_lookup",
        "scope3_categories",
        ["org_id", "reporting_period_id", "category_number"],
    )

    # 4. activity_scope_classifications
    op.create_table(
        "activity_scope_classifications",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("activity_record_id", sa.Uuid(), nullable=False),
        sa.Column("calculation_result_id", sa.Uuid(), nullable=True),
        sa.Column("reporting_period_id", sa.Uuid(), nullable=True),
        sa.Column("scope", sa.String(length=30), nullable=False, server_default="UNCLASSIFIED"),
        sa.Column("scope3_category_number", sa.Integer(), nullable=True),
        sa.Column("scope3_category_name", sa.String(length=255), nullable=True),
        sa.Column("rule_id", sa.Uuid(), nullable=True),
        sa.Column("rule_code", sa.String(length=100), nullable=False, server_default="UNCLASSIFIED"),
        sa.Column("classification_version", sa.String(length=40), nullable=False, server_default="scope-cls-v1.0"),
        sa.Column("classification_status", sa.String(length=40), nullable=False, server_default="UNCLASSIFIED"),
        sa.Column("classification_source", sa.String(length=50), nullable=False, server_default="DETERMINISTIC_RULE"),
        sa.Column("ownership_control", sa.String(length=80), nullable=True),
        sa.Column("boundary_approach", sa.String(length=50), nullable=True),
        sa.Column("rationale", json_type, nullable=True),
        sa.Column("reviewer_id", sa.Uuid(), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("review_comments", sa.Text(), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("is_locked", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["org_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["activity_record_id"], ["activity_records.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["calculation_result_id"], ["calculation_results.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["reporting_period_id"], ["reporting_periods.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["rule_id"], ["scope_classification_rules.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["reviewer_id"], ["user_profiles.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_activity_scope_classifications_org_id", "activity_scope_classifications", ["org_id"])
    op.create_index(
        "ix_activity_scope_classifications_activity_record_id",
        "activity_scope_classifications",
        ["activity_record_id"],
    )
    op.create_index(
        "ix_activity_scope_classifications_calculation_result_id",
        "activity_scope_classifications",
        ["calculation_result_id"],
    )
    op.create_index(
        "ix_activity_scope_classifications_reporting_period_id",
        "activity_scope_classifications",
        ["reporting_period_id"],
    )
    op.create_index("ix_activity_scope_classifications_scope", "activity_scope_classifications", ["scope"])
    op.create_index(
        "ix_activity_scope_classifications_scope3_category_number",
        "activity_scope_classifications",
        ["scope3_category_number"],
    )
    op.create_index(
        "ix_activity_scope_classifications_classification_status",
        "activity_scope_classifications",
        ["classification_status"],
    )
    op.create_index("ix_activity_scope_classifications_is_active", "activity_scope_classifications", ["is_active"])
    op.create_index(
        "ix_act_scope_cls_active",
        "activity_scope_classifications",
        ["org_id", "activity_record_id", "is_active"],
    )
    op.create_index(
        "ix_act_scope_cls_period",
        "activity_scope_classifications",
        ["org_id", "reporting_period_id", "scope"],
    )

    # 5. emissions_intensity_metrics
    op.create_table(
        "emissions_intensity_metrics",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("reporting_period_id", sa.Uuid(), nullable=False),
        sa.Column("metric_name", sa.String(length=255), nullable=False),
        sa.Column("numerator_scope", sa.String(length=30), nullable=False, server_default="all"),
        sa.Column("denominator_value", sa.Numeric(precision=24, scale=10), nullable=True),
        sa.Column("denominator_unit", sa.String(length=80), nullable=False),
        sa.Column("source_evidence_id", sa.Uuid(), nullable=True),
        sa.Column("source_reference", sa.String(length=255), nullable=True),
        sa.Column("methodology", sa.Text(), nullable=True),
        sa.Column("is_verified", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("verified_by", sa.Uuid(), nullable=True),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["org_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["reporting_period_id"], ["reporting_periods.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["source_evidence_id"], ["evidence_files.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["verified_by"], ["user_profiles.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["created_by"], ["user_profiles.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_emissions_intensity_metrics_org_id", "emissions_intensity_metrics", ["org_id"])
    op.create_index(
        "ix_emissions_intensity_metrics_reporting_period_id",
        "emissions_intensity_metrics",
        ["reporting_period_id"],
    )
    op.create_index(
        "ix_intensity_org_period",
        "emissions_intensity_metrics",
        ["org_id", "reporting_period_id"],
    )

    # 6. emissions_analytics_snapshots
    op.create_table(
        "emissions_analytics_snapshots",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("reporting_period_id", sa.Uuid(), nullable=False),
        sa.Column("calculation_run_id", sa.Uuid(), nullable=True),
        sa.Column("worksheet_version_id", sa.Uuid(), nullable=True),
        sa.Column("is_approved_baseline", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("classification_version", sa.String(length=40), nullable=False, server_default="scope-cls-v1.0"),
        sa.Column("total_emissions_kg_co2e", sa.Numeric(precision=24, scale=10), nullable=False, server_default="0"),
        sa.Column("total_emissions_t_co2e", sa.Numeric(precision=24, scale=6), nullable=False, server_default="0"),
        sa.Column("scope1_t_co2e", sa.Numeric(precision=24, scale=6), nullable=False, server_default="0"),
        sa.Column("scope2_t_co2e", sa.Numeric(precision=24, scale=6), nullable=False, server_default="0"),
        sa.Column("scope3_t_co2e", sa.Numeric(precision=24, scale=6), nullable=False, server_default="0"),
        sa.Column("unclassified_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("completeness_pct", sa.Numeric(precision=6, scale=2), nullable=False, server_default="0"),
        sa.Column("analytics_payload", json_type, nullable=True),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["org_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["reporting_period_id"], ["reporting_periods.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["calculation_run_id"], ["calculation_runs.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["worksheet_version_id"], ["worksheet_versions.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["created_by"], ["user_profiles.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_emissions_analytics_snapshots_org_id", "emissions_analytics_snapshots", ["org_id"])
    op.create_index(
        "ix_emissions_analytics_snapshots_reporting_period_id",
        "emissions_analytics_snapshots",
        ["reporting_period_id"],
    )
    op.create_index(
        "ix_emissions_analytics_snapshots_calculation_run_id",
        "emissions_analytics_snapshots",
        ["calculation_run_id"],
    )
    op.create_index(
        "ix_emissions_analytics_snapshots_worksheet_version_id",
        "emissions_analytics_snapshots",
        ["worksheet_version_id"],
    )
    op.create_index(
        "ix_analytics_snap_org_period",
        "emissions_analytics_snapshots",
        ["org_id", "reporting_period_id", "created_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_analytics_snap_org_period", table_name="emissions_analytics_snapshots")
    op.drop_index("ix_emissions_analytics_snapshots_worksheet_version_id", table_name="emissions_analytics_snapshots")
    op.drop_index("ix_emissions_analytics_snapshots_calculation_run_id", table_name="emissions_analytics_snapshots")
    op.drop_index("ix_emissions_analytics_snapshots_reporting_period_id", table_name="emissions_analytics_snapshots")
    op.drop_index("ix_emissions_analytics_snapshots_org_id", table_name="emissions_analytics_snapshots")
    op.drop_table("emissions_analytics_snapshots")

    op.drop_index("ix_intensity_org_period", table_name="emissions_intensity_metrics")
    op.drop_index("ix_emissions_intensity_metrics_reporting_period_id", table_name="emissions_intensity_metrics")
    op.drop_index("ix_emissions_intensity_metrics_org_id", table_name="emissions_intensity_metrics")
    op.drop_table("emissions_intensity_metrics")

    op.drop_index("ix_act_scope_cls_period", table_name="activity_scope_classifications")
    op.drop_index("ix_act_scope_cls_active", table_name="activity_scope_classifications")
    op.drop_index("ix_activity_scope_classifications_is_active", table_name="activity_scope_classifications")
    op.drop_index("ix_activity_scope_classifications_classification_status", table_name="activity_scope_classifications")
    op.drop_index("ix_activity_scope_classifications_scope3_category_number", table_name="activity_scope_classifications")
    op.drop_index("ix_activity_scope_classifications_scope", table_name="activity_scope_classifications")
    op.drop_index("ix_activity_scope_classifications_reporting_period_id", table_name="activity_scope_classifications")
    op.drop_index("ix_activity_scope_classifications_calculation_result_id", table_name="activity_scope_classifications")
    op.drop_index("ix_activity_scope_classifications_activity_record_id", table_name="activity_scope_classifications")
    op.drop_index("ix_activity_scope_classifications_org_id", table_name="activity_scope_classifications")
    op.drop_table("activity_scope_classifications")

    op.drop_index("ix_scope3_cat_lookup", table_name="scope3_categories")
    op.drop_index("ix_scope3_categories_reporting_period_id", table_name="scope3_categories")
    op.drop_index("ix_scope3_categories_org_id", table_name="scope3_categories")
    op.drop_table("scope3_categories")

    op.drop_index("ix_boundary_settings_org_period", table_name="reporting_boundary_settings")
    op.drop_index("ix_reporting_boundary_settings_reporting_period_id", table_name="reporting_boundary_settings")
    op.drop_index("ix_reporting_boundary_settings_org_id", table_name="reporting_boundary_settings")
    op.drop_table("reporting_boundary_settings")

    op.drop_index("ix_scope_rules_lookup", table_name="scope_classification_rules")
    op.drop_index("ix_scope_classification_rules_org_id", table_name="scope_classification_rules")
    op.drop_table("scope_classification_rules")
