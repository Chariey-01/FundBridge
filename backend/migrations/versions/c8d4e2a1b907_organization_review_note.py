"""separate internal organization review notes from the public explanation

Revision ID: c8d4e2a1b907
Revises: f1b8c0d2e345
"""
from alembic import op
import sqlalchemy as sa


revision = "c8d4e2a1b907"
down_revision = "f1b8c0d2e345"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("organization", schema=None) as batch_op:
        batch_op.add_column(sa.Column("internal_review_note", sa.String(length=2000), nullable=True))


def downgrade():
    with op.batch_alter_table("organization", schema=None) as batch_op:
        batch_op.drop_column("internal_review_note")
