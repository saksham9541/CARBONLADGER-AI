"""phase5_source_ledger_and_conversion_logs

Revision ID: 1647a2f5d769
Revises: 92e5ed24e63a
Create Date: 2026-12-01 23:16:16.260715

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "1647a2f5d769"
down_revision: Union[str, None] = "92e5ed24e63a"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    json_type = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")

    # 1. Create conversion_logs table
    op.create_table(
        "conversion_logs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("activity_record_id", sa.Uuid(), nullable=False),
        sa.Column("input_quantity", sa.Numeric(precision=24, scale=10), nullable=False),
        sa.Column("input_unit", sa.String(length=50), nullable=False),
        sa.Column("output_quantity", sa.Numeric(precision=24, scale=10), nullable=True),
        sa.Column("output_unit", sa.String(length=50), nullable=True),
        sa.Column("conversion_factor", sa.Numeric(precision=24, scale=10), nullable=True),
        sa.Column("formula", sa.String(length=255), nullable=True),
        sa.Column("rule_id", sa.String(length=100), nullable=False),
        sa.Column("rule_version", sa.String(length=50), nullable=False),
        sa.Column("dimension", sa.String(length=50), nullable=True),
        sa.Column("status", sa.String(length=50), nullable=False),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["activity_record_id"], ["activity_records.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["created_by"], ["user_profiles.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["org_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    with op.batch_alter_table("conversion_logs", schema=None) as batch_op:
        batch_op.create_index(
            batch_op.f("ix_conversion_logs_activity_record_id"),
            ["activity_record_id"],
            unique=False,
        )
        batch_op.create_index(
            batch_op.f("ix_conversion_logs_org_id"),
            ["org_id"],
            unique=False,
        )

    # 2. Extend activity_records with provenance, corrections, duplicate flags, and numeric precision
    with op.batch_alter_table("activity_records", schema=None) as batch_op:
        batch_op.add_column(sa.Column("activity_type", sa.String(length=100), nullable=True))
        batch_op.add_column(sa.Column("supplier_name", sa.String(length=255), nullable=True))
        batch_op.add_column(sa.Column("invoice_number", sa.String(length=100), nullable=True))
        batch_op.add_column(sa.Column("source_locator", sa.String(length=500), nullable=True))
        batch_op.add_column(
            sa.Column(
                "source_locator_status",
                sa.String(length=30),
                nullable=False,
                server_default="missing",
            )
        )
        batch_op.add_column(sa.Column("source_text", sa.Text(), nullable=True))
        batch_op.add_column(sa.Column("extraction_model", sa.String(length=100), nullable=True))
        batch_op.add_column(
            sa.Column(
                "extraction_status",
                sa.String(length=50),
                nullable=False,
                server_default="extracted",
            )
        )
        batch_op.add_column(
            sa.Column(
                "is_corrected",
                sa.Boolean(),
                nullable=False,
                server_default=sa.false(),
            )
        )
        batch_op.add_column(
            sa.Column("corrected_value", sa.Numeric(precision=24, scale=10), nullable=True)
        )
        batch_op.add_column(sa.Column("corrected_unit", sa.String(length=50), nullable=True))
        batch_op.add_column(
            sa.Column(
                "verification_status",
                sa.String(length=50),
                nullable=False,
                server_default="unverified",
            )
        )
        batch_op.add_column(sa.Column("verified_by", sa.Uuid(), nullable=True))
        batch_op.add_column(sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True))
        batch_op.add_column(sa.Column("verification_notes", sa.Text(), nullable=True))
        batch_op.add_column(
            sa.Column(
                "has_duplicate_warning",
                sa.Boolean(),
                nullable=False,
                server_default=sa.false(),
            )
        )
        batch_op.add_column(
            sa.Column(
                "duplicate_review_status",
                sa.String(length=50),
                nullable=False,
                server_default="none",
            )
        )
        batch_op.add_column(sa.Column("duplicate_warnings", json_type, nullable=True))
        batch_op.add_column(sa.Column("notes", sa.Text(), nullable=True))

        batch_op.alter_column(
            "period_id",
            existing_type=sa.UUID(),
            nullable=True,
        )
        batch_op.alter_column(
            "raw_value",
            existing_type=sa.Numeric(precision=18, scale=6),
            type_=sa.Numeric(precision=24, scale=10),
            existing_nullable=True,
        )
        batch_op.alter_column(
            "normalised_value",
            existing_type=sa.Numeric(precision=18, scale=6),
            type_=sa.Numeric(precision=24, scale=10),
            existing_nullable=True,
        )

        batch_op.create_foreign_key(
            "fk_activity_records_verified_by",
            "user_profiles",
            ["verified_by"],
            ["id"],
            ondelete="SET NULL",
        )

        batch_op.create_index(
            batch_op.f("ix_activity_records_activity_type"),
            ["activity_type"],
            unique=False,
        )
        batch_op.create_index(
            batch_op.f("ix_activity_records_has_duplicate_warning"),
            ["has_duplicate_warning"],
            unique=False,
        )
        batch_op.create_index(
            batch_op.f("ix_activity_records_invoice_number"),
            ["invoice_number"],
            unique=False,
        )
        batch_op.create_index(
            "ix_activity_records_org_invoice",
            ["org_id", "invoice_number"],
            unique=False,
        )
        batch_op.create_index(
            "ix_activity_records_org_verification",
            ["org_id", "verification_status"],
            unique=False,
        )
        batch_op.create_index(
            batch_op.f("ix_activity_records_supplier_name"),
            ["supplier_name"],
            unique=False,
        )
        batch_op.create_index(
            batch_op.f("ix_activity_records_verification_status"),
            ["verification_status"],
            unique=False,
        )

    # 3. Extend activity_revisions with normalized deltas and structured JSON audit data
    with op.batch_alter_table("activity_revisions", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column(
                "field_changed",
                sa.String(length=100),
                nullable=False,
                server_default="quantity_and_unit",
            )
        )
        batch_op.add_column(
            sa.Column("previous_normalized_value", sa.Numeric(precision=24, scale=10), nullable=True)
        )
        batch_op.add_column(
            sa.Column("previous_normalized_unit", sa.String(length=50), nullable=True)
        )
        batch_op.add_column(
            sa.Column("new_normalized_value", sa.Numeric(precision=24, scale=10), nullable=True)
        )
        batch_op.add_column(
            sa.Column("new_normalized_unit", sa.String(length=50), nullable=True)
        )
        batch_op.add_column(sa.Column("previous_data", json_type, nullable=True))
        batch_op.add_column(sa.Column("new_data", json_type, nullable=True))
        batch_op.alter_column(
            "previous_value",
            existing_type=sa.Numeric(precision=18, scale=6),
            type_=sa.Numeric(precision=24, scale=10),
            existing_nullable=True,
        )
        batch_op.alter_column(
            "new_value",
            existing_type=sa.Numeric(precision=18, scale=6),
            type_=sa.Numeric(precision=24, scale=10),
            existing_nullable=True,
        )


def downgrade() -> None:
    with op.batch_alter_table("activity_revisions", schema=None) as batch_op:
        batch_op.alter_column(
            "new_value",
            existing_type=sa.Numeric(precision=24, scale=10),
            type_=sa.Numeric(precision=18, scale=6),
            existing_nullable=True,
        )
        batch_op.alter_column(
            "previous_value",
            existing_type=sa.Numeric(precision=24, scale=10),
            type_=sa.Numeric(precision=18, scale=6),
            existing_nullable=True,
        )
        batch_op.drop_column("new_data")
        batch_op.drop_column("previous_data")
        batch_op.drop_column("new_normalized_unit")
        batch_op.drop_column("new_normalized_value")
        batch_op.drop_column("previous_normalized_unit")
        batch_op.drop_column("previous_normalized_value")
        batch_op.drop_column("field_changed")

    with op.batch_alter_table("activity_records", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_activity_records_verification_status"))
        batch_op.drop_index(batch_op.f("ix_activity_records_supplier_name"))
        batch_op.drop_index("ix_activity_records_org_verification")
        batch_op.drop_index("ix_activity_records_org_invoice")
        batch_op.drop_index(batch_op.f("ix_activity_records_invoice_number"))
        batch_op.drop_index(batch_op.f("ix_activity_records_has_duplicate_warning"))
        batch_op.drop_index(batch_op.f("ix_activity_records_activity_type"))
        batch_op.drop_constraint("fk_activity_records_verified_by", type_="foreignkey")
        batch_op.alter_column(
            "normalised_value",
            existing_type=sa.Numeric(precision=24, scale=10),
            type_=sa.Numeric(precision=18, scale=6),
            existing_nullable=True,
        )
        batch_op.alter_column(
            "raw_value",
            existing_type=sa.Numeric(precision=24, scale=10),
            type_=sa.Numeric(precision=18, scale=6),
            existing_nullable=True,
        )
        batch_op.drop_column("notes")
        batch_op.drop_column("duplicate_warnings")
        batch_op.drop_column("duplicate_review_status")
        batch_op.drop_column("has_duplicate_warning")
        batch_op.drop_column("verification_notes")
        batch_op.drop_column("verified_at")
        batch_op.drop_column("verified_by")
        batch_op.drop_column("verification_status")
        batch_op.drop_column("corrected_unit")
        batch_op.drop_column("corrected_value")
        batch_op.drop_column("is_corrected")
        batch_op.drop_column("extraction_status")
        batch_op.drop_column("extraction_model")
        batch_op.drop_column("source_text")
        batch_op.drop_column("source_locator_status")
        batch_op.drop_column("source_locator")
        batch_op.drop_column("invoice_number")
        batch_op.drop_column("supplier_name")
        batch_op.drop_column("activity_type")

    with op.batch_alter_table("conversion_logs", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_conversion_logs_org_id"))
        batch_op.drop_index(batch_op.f("ix_conversion_logs_activity_record_id"))

    op.drop_table("conversion_logs")
