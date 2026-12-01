"""phase6_emission_factor_registry_and_calculations

Revision ID: 4a9c8e21b7d3
Revises: 1647a2f5d769
Create Date: 2026-12-01 23:38:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "4a9c8e21b7d3"
down_revision: Union[str, None] = "1647a2f5d769"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    json_type = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")

    # 1. Create emission_factor_sets
    op.create_table(
        "emission_factor_sets",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=True),
        sa.Column("ownership_scope", sa.String(length=30), nullable=False, server_default="organization"),
        sa.Column("set_name", sa.String(length=255), nullable=False),
        sa.Column("file_name", sa.String(length=255), nullable=False),
        sa.Column("file_hash", sa.String(length=64), nullable=False),
        sa.Column("source_name", sa.String(length=100), nullable=False),
        sa.Column("source_reference", sa.String(length=255), nullable=True),
        sa.Column("version", sa.String(length=50), nullable=False),
        sa.Column("applicable_year", sa.Integer(), nullable=False),
        sa.Column("geography", sa.String(length=100), nullable=False),
        sa.Column("effective_from", sa.Date(), nullable=True),
        sa.Column("effective_to", sa.Date(), nullable=True),
        sa.Column("approval_status", sa.String(length=50), nullable=False, server_default="draft"),
        sa.Column("column_mapping", json_type, nullable=True),
        sa.Column("validation_errors", json_type, nullable=True),
        sa.Column("parent_set_id", sa.Uuid(), nullable=True),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("approved_by", sa.Uuid(), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("archived_by", sa.Uuid(), nullable=True),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["org_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["parent_set_id"], ["emission_factor_sets.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["created_by"], ["user_profiles.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["approved_by"], ["user_profiles.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["archived_by"], ["user_profiles.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "org_id", "source_name", "version", "applicable_year", "geography",
            name="uq_org_factor_set_version",
        ),
    )
    with op.batch_alter_table("emission_factor_sets", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_emission_factor_sets_org_id"), ["org_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_emission_factor_sets_ownership_scope"), ["ownership_scope"], unique=False)
        batch_op.create_index(batch_op.f("ix_emission_factor_sets_file_hash"), ["file_hash"], unique=False)
        batch_op.create_index(batch_op.f("ix_emission_factor_sets_applicable_year"), ["applicable_year"], unique=False)
        batch_op.create_index(batch_op.f("ix_emission_factor_sets_approval_status"), ["approval_status"], unique=False)
        batch_op.create_index("ix_emission_factor_sets_org_status", ["org_id", "approval_status"], unique=False)

    # 2. Extend emission_factors
    with op.batch_alter_table("emission_factors", schema=None) as batch_op:
        batch_op.add_column(sa.Column("factor_set_id", sa.Uuid(), nullable=True))
        batch_op.add_column(sa.Column("ownership_scope", sa.String(length=30), nullable=False, server_default="organization"))
        batch_op.add_column(sa.Column("factor_name", sa.String(length=255), nullable=False, server_default=""))
        batch_op.add_column(sa.Column("activity_type", sa.String(length=100), nullable=False, server_default=""))
        batch_op.add_column(sa.Column("activity_unit", sa.String(length=50), nullable=False, server_default=""))
        batch_op.add_column(sa.Column("geography", sa.String(length=100), nullable=False, server_default="GLOBAL"))
        batch_op.add_column(sa.Column("applicable_year", sa.Integer(), nullable=False, server_default="2026"))
        batch_op.add_column(sa.Column("effective_from", sa.Date(), nullable=True))
        batch_op.add_column(sa.Column("effective_to", sa.Date(), nullable=True))
        batch_op.add_column(sa.Column("source_name", sa.String(length=100), nullable=False, server_default=""))
        batch_op.add_column(sa.Column("source_reference", sa.String(length=255), nullable=True))
        batch_op.add_column(sa.Column("version", sa.String(length=50), nullable=False, server_default="1.0"))
        batch_op.add_column(sa.Column("approval_status", sa.String(length=50), nullable=False, server_default="draft"))
        batch_op.add_column(sa.Column("gwp_methodology", sa.String(length=100), nullable=True))
        batch_op.add_column(sa.Column("gas_breakdown", json_type, nullable=True))
        batch_op.add_column(sa.Column("allows_negative", sa.Boolean(), nullable=False, server_default=sa.false()))
        batch_op.add_column(sa.Column("created_by", sa.Uuid(), nullable=True))

        batch_op.alter_column("version_id", existing_type=sa.UUID(), nullable=True)
        batch_op.alter_column("org_id", existing_type=sa.UUID(), nullable=True)
        batch_op.alter_column(
            "value",
            existing_type=sa.Numeric(precision=18, scale=8),
            type_=sa.Numeric(precision=24, scale=10),
            existing_nullable=False,
        )

        batch_op.create_foreign_key(
            "fk_emission_factors_factor_set_id",
            "emission_factor_sets",
            ["factor_set_id"],
            ["id"],
            ondelete="CASCADE",
        )
        batch_op.create_foreign_key(
            "fk_emission_factors_created_by",
            "user_profiles",
            ["created_by"],
            ["id"],
            ondelete="SET NULL",
        )
        batch_op.create_unique_constraint("uq_factor_set_factor_id", ["factor_set_id", "factor_id"])
        batch_op.create_index(batch_op.f("ix_emission_factors_factor_set_id"), ["factor_set_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_emission_factors_activity_type"), ["activity_type"], unique=False)
        batch_op.create_index(batch_op.f("ix_emission_factors_geography"), ["geography"], unique=False)
        batch_op.create_index(batch_op.f("ix_emission_factors_applicable_year"), ["applicable_year"], unique=False)
        batch_op.create_index(batch_op.f("ix_emission_factors_approval_status"), ["approval_status"], unique=False)
        batch_op.create_index(
            "ix_factors_match_lookup",
            ["org_id", "activity_type", "geography", "applicable_year", "approval_status"],
            unique=False,
        )

    # 3. Extend factor_approvals
    with op.batch_alter_table("factor_approvals", schema=None) as batch_op:
        batch_op.add_column(sa.Column("factor_set_id", sa.Uuid(), nullable=True))
        batch_op.add_column(sa.Column("action", sa.String(length=50), nullable=False, server_default="approved"))
        batch_op.alter_column("version_id", existing_type=sa.UUID(), nullable=True)
        batch_op.alter_column("org_id", existing_type=sa.UUID(), nullable=True)
        batch_op.create_foreign_key(
            "fk_factor_approvals_factor_set_id",
            "emission_factor_sets",
            ["factor_set_id"],
            ["id"],
            ondelete="CASCADE",
        )
        batch_op.create_index(batch_op.f("ix_factor_approvals_factor_set_id"), ["factor_set_id"], unique=False)

    # 4. Extend activity_records with optional scope, geography, and manual factor override tracking
    with op.batch_alter_table("activity_records", schema=None) as batch_op:
        batch_op.add_column(sa.Column("scope", sa.String(length=20), nullable=True))
        batch_op.add_column(sa.Column("geography", sa.String(length=100), nullable=True))
        batch_op.add_column(sa.Column("manual_factor_id", sa.Uuid(), nullable=True))
        batch_op.add_column(sa.Column("manual_factor_set_by", sa.Uuid(), nullable=True))
        batch_op.add_column(sa.Column("manual_factor_reason", sa.Text(), nullable=True))
        batch_op.add_column(sa.Column("manual_factor_selected_at", sa.DateTime(timezone=True), nullable=True))
        batch_op.create_foreign_key(
            "fk_activity_records_manual_factor_id",
            "emission_factors",
            ["manual_factor_id"],
            ["id"],
            ondelete="SET NULL",
        )
        batch_op.create_foreign_key(
            "fk_activity_records_manual_factor_set_by",
            "user_profiles",
            ["manual_factor_set_by"],
            ["id"],
            ondelete="SET NULL",
        )

    # 5. Create calculation_runs
    op.create_table(
        "calculation_runs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("period_id", sa.Uuid(), nullable=True),
        sa.Column("factor_set_id", sa.Uuid(), nullable=True),
        sa.Column("factor_set_version", sa.String(length=50), nullable=True),
        sa.Column("status", sa.String(length=50), nullable=False),
        sa.Column("calc_engine_version", sa.String(length=50), nullable=False),
        sa.Column("rounding_policy", sa.String(length=120), nullable=False),
        sa.Column("total_records_processed", sa.Integer(), nullable=False),
        sa.Column("matched_count", sa.Integer(), nullable=False),
        sa.Column("missing_count", sa.Integer(), nullable=False),
        sa.Column("ambiguous_count", sa.Integer(), nullable=False),
        sa.Column("error_count", sa.Integer(), nullable=False),
        sa.Column("total_emissions_kg_co2e", sa.Numeric(precision=24, scale=10), nullable=False),
        sa.Column("total_emissions_t_co2e", sa.Numeric(precision=24, scale=10), nullable=False),
        sa.Column("scope1_kg_co2e", sa.Numeric(precision=24, scale=10), nullable=False),
        sa.Column("scope2_kg_co2e", sa.Numeric(precision=24, scale=10), nullable=False),
        sa.Column("scope3_kg_co2e", sa.Numeric(precision=24, scale=10), nullable=False),
        sa.Column("triggered_by", sa.Uuid(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("error_summary", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["org_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["period_id"], ["reporting_periods.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["factor_set_id"], ["emission_factor_sets.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["triggered_by"], ["user_profiles.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    with op.batch_alter_table("calculation_runs", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_calculation_runs_org_id"), ["org_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_calculation_runs_period_id"), ["period_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_calculation_runs_factor_set_id"), ["factor_set_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_calculation_runs_status"), ["status"], unique=False)
        batch_op.create_index("ix_calculation_runs_org_period", ["org_id", "period_id", "created_at"], unique=False)

    # 6. Create calculation_results
    op.create_table(
        "calculation_results",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("period_id", sa.Uuid(), nullable=True),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("activity_record_id", sa.Uuid(), nullable=False),
        sa.Column("emission_factor_id", sa.Uuid(), nullable=True),
        sa.Column("factor_set_id", sa.Uuid(), nullable=True),
        sa.Column("factor_version", sa.String(length=50), nullable=True),
        sa.Column("factor_name", sa.String(length=255), nullable=True),
        sa.Column("factor_source", sa.String(length=255), nullable=True),
        sa.Column("activity_quantity", sa.Numeric(precision=24, scale=10), nullable=True),
        sa.Column("activity_unit", sa.String(length=50), nullable=True),
        sa.Column("emission_factor_value", sa.Numeric(precision=24, scale=10), nullable=True),
        sa.Column("emission_factor_unit", sa.String(length=50), nullable=True),
        sa.Column("formula", sa.String(length=500), nullable=True),
        sa.Column("unrounded_emissions", sa.Numeric(precision=28, scale=12), nullable=True),
        sa.Column("rounded_emissions", sa.Numeric(precision=24, scale=6), nullable=True),
        sa.Column("emissions_t_co2e", sa.Numeric(precision=24, scale=6), nullable=True),
        sa.Column("result_unit", sa.String(length=50), nullable=False),
        sa.Column("scope", sa.String(length=20), nullable=True),
        sa.Column("calculation_status", sa.String(length=50), nullable=False),
        sa.Column("match_outcome", sa.String(length=50), nullable=False),
        sa.Column("candidate_factor_ids", json_type, nullable=True),
        sa.Column("warnings", json_type, nullable=True),
        sa.Column("gas_breakdown", json_type, nullable=True),
        sa.Column("is_manual_factor_override", sa.Boolean(), nullable=False),
        sa.Column("override_reason", sa.Text(), nullable=True),
        sa.Column("is_stale", sa.Boolean(), nullable=False),
        sa.Column("stale_reason", sa.Text(), nullable=True),
        sa.Column("evidence_file_id", sa.Uuid(), nullable=True),
        sa.Column("source_locator", sa.String(length=500), nullable=True),
        sa.Column("normalization_rule_id", sa.String(length=100), nullable=True),
        sa.Column("calc_engine_version", sa.String(length=50), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["org_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["period_id"], ["reporting_periods.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["run_id"], ["calculation_runs.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["activity_record_id"], ["activity_records.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["emission_factor_id"], ["emission_factors.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["factor_set_id"], ["emission_factor_sets.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    with op.batch_alter_table("calculation_results", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_calculation_results_org_id"), ["org_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_calculation_results_period_id"), ["period_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_calculation_results_run_id"), ["run_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_calculation_results_activity_record_id"), ["activity_record_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_calculation_results_emission_factor_id"), ["emission_factor_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_calculation_results_calculation_status"), ["calculation_status"], unique=False)
        batch_op.create_index(batch_op.f("ix_calculation_results_is_stale"), ["is_stale"], unique=False)
        batch_op.create_index("ix_calc_results_org_activity", ["org_id", "activity_record_id"], unique=False)

    # 7. Create calculation_logs
    op.create_table(
        "calculation_logs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("activity_record_id", sa.Uuid(), nullable=True),
        sa.Column("emission_factor_id", sa.Uuid(), nullable=True),
        sa.Column("level", sa.String(length=20), nullable=False),
        sa.Column("match_outcome", sa.String(length=50), nullable=False),
        sa.Column("formula_version", sa.String(length=50), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("details", json_type, nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["org_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["run_id"], ["calculation_runs.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["activity_record_id"], ["activity_records.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    with op.batch_alter_table("calculation_logs", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_calculation_logs_org_id"), ["org_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_calculation_logs_run_id"), ["run_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_calculation_logs_activity_record_id"), ["activity_record_id"], unique=False)


def downgrade() -> None:
    with op.batch_alter_table("calculation_logs", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_calculation_logs_activity_record_id"))
        batch_op.drop_index(batch_op.f("ix_calculation_logs_run_id"))
        batch_op.drop_index(batch_op.f("ix_calculation_logs_org_id"))
    op.drop_table("calculation_logs")

    with op.batch_alter_table("calculation_results", schema=None) as batch_op:
        batch_op.drop_index("ix_calc_results_org_activity")
        batch_op.drop_index(batch_op.f("ix_calculation_results_is_stale"))
        batch_op.drop_index(batch_op.f("ix_calculation_results_calculation_status"))
        batch_op.drop_index(batch_op.f("ix_calculation_results_emission_factor_id"))
        batch_op.drop_index(batch_op.f("ix_calculation_results_activity_record_id"))
        batch_op.drop_index(batch_op.f("ix_calculation_results_run_id"))
        batch_op.drop_index(batch_op.f("ix_calculation_results_period_id"))
        batch_op.drop_index(batch_op.f("ix_calculation_results_org_id"))
    op.drop_table("calculation_results")

    with op.batch_alter_table("calculation_runs", schema=None) as batch_op:
        batch_op.drop_index("ix_calculation_runs_org_period")
        batch_op.drop_index(batch_op.f("ix_calculation_runs_status"))
        batch_op.drop_index(batch_op.f("ix_calculation_runs_factor_set_id"))
        batch_op.drop_index(batch_op.f("ix_calculation_runs_period_id"))
        batch_op.drop_index(batch_op.f("ix_calculation_runs_org_id"))
    op.drop_table("calculation_runs")

    with op.batch_alter_table("activity_records", schema=None) as batch_op:
        batch_op.drop_constraint("fk_activity_records_manual_factor_set_by", type_="foreignkey")
        batch_op.drop_constraint("fk_activity_records_manual_factor_id", type_="foreignkey")
        batch_op.drop_column("manual_factor_selected_at")
        batch_op.drop_column("manual_factor_reason")
        batch_op.drop_column("manual_factor_set_by")
        batch_op.drop_column("manual_factor_id")
        batch_op.drop_column("geography")
        batch_op.drop_column("scope")

    with op.batch_alter_table("factor_approvals", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_factor_approvals_factor_set_id"))
        batch_op.drop_constraint("fk_factor_approvals_factor_set_id", type_="foreignkey")
        batch_op.drop_column("action")
        batch_op.drop_column("factor_set_id")

    with op.batch_alter_table("emission_factors", schema=None) as batch_op:
        batch_op.drop_index("ix_factors_match_lookup")
        batch_op.drop_index(batch_op.f("ix_emission_factors_approval_status"))
        batch_op.drop_index(batch_op.f("ix_emission_factors_applicable_year"))
        batch_op.drop_index(batch_op.f("ix_emission_factors_geography"))
        batch_op.drop_index(batch_op.f("ix_emission_factors_activity_type"))
        batch_op.drop_index(batch_op.f("ix_emission_factors_factor_set_id"))
        batch_op.drop_constraint("uq_factor_set_factor_id", type_="unique")
        batch_op.drop_constraint("fk_emission_factors_created_by", type_="foreignkey")
        batch_op.drop_constraint("fk_emission_factors_factor_set_id", type_="foreignkey")
        batch_op.alter_column(
            "value",
            existing_type=sa.Numeric(precision=24, scale=10),
            type_=sa.Numeric(precision=18, scale=8),
            existing_nullable=False,
        )
        batch_op.drop_column("created_by")
        batch_op.drop_column("allows_negative")
        batch_op.drop_column("gas_breakdown")
        batch_op.drop_column("gwp_methodology")
        batch_op.drop_column("approval_status")
        batch_op.drop_column("version")
        batch_op.drop_column("source_reference")
        batch_op.drop_column("source_name")
        batch_op.drop_column("effective_to")
        batch_op.drop_column("effective_from")
        batch_op.drop_column("applicable_year")
        batch_op.drop_column("geography")
        batch_op.drop_column("activity_unit")
        batch_op.drop_column("activity_type")
        batch_op.drop_column("factor_name")
        batch_op.drop_column("ownership_scope")
        batch_op.drop_column("factor_set_id")

    with op.batch_alter_table("emission_factor_sets", schema=None) as batch_op:
        batch_op.drop_index("ix_emission_factor_sets_org_status")
        batch_op.drop_index(batch_op.f("ix_emission_factor_sets_approval_status"))
        batch_op.drop_index(batch_op.f("ix_emission_factor_sets_applicable_year"))
        batch_op.drop_index(batch_op.f("ix_emission_factor_sets_file_hash"))
        batch_op.drop_index(batch_op.f("ix_emission_factor_sets_ownership_scope"))
        batch_op.drop_index(batch_op.f("ix_emission_factor_sets_org_id"))
    op.drop_table("emission_factor_sets")
