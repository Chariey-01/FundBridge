"""organizations as first-class campaign owners

Revision ID: f1b8c0d2e345
Revises: e4a6c8d9f012
"""
from alembic import op
import sqlalchemy as sa


revision = "f1b8c0d2e345"
down_revision = "e4a6c8d9f012"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "organization",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("legal_name", sa.String(length=200), nullable=False),
        sa.Column("display_name", sa.String(length=160), nullable=False),
        sa.Column("slug", sa.String(length=180), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("country_code", sa.String(length=2), nullable=False),
        sa.Column("verification_status", sa.String(length=32), nullable=False),
        sa.Column("rejection_reason", sa.String(length=500), nullable=True),
        sa.Column("created_by_user_id", sa.String(length=36), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["created_by_user_id"], ["user.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("slug"),
    )
    with op.batch_alter_table("organization", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_organization_created_by_user_id"), ["created_by_user_id"], unique=False)

    op.create_table(
        "organization_membership",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("organization_id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("role", sa.String(length=32), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["organization_id"], ["organization.id"]),
        sa.ForeignKeyConstraint(["user_id"], ["user.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("organization_id", "user_id", name="uq_organization_membership_org_user"),
    )
    with op.batch_alter_table("organization_membership", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_organization_membership_organization_id"), ["organization_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_organization_membership_user_id"), ["user_id"], unique=False)

    with op.batch_alter_table("campaign", schema=None) as batch_op:
        batch_op.add_column(sa.Column("organization_id", sa.String(length=36), nullable=True))
        batch_op.create_index(batch_op.f("ix_campaign_organization_id"), ["organization_id"], unique=False)
        batch_op.create_foreign_key("fk_campaign_organization_id", "organization", ["organization_id"], ["id"])


def downgrade():
    with op.batch_alter_table("campaign", schema=None) as batch_op:
        batch_op.drop_constraint("fk_campaign_organization_id", type_="foreignkey")
        batch_op.drop_index(batch_op.f("ix_campaign_organization_id"))
        batch_op.drop_column("organization_id")
    op.drop_table("organization_membership")
    op.drop_table("organization")
