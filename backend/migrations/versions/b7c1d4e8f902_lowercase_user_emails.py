"""store user emails in lowercase

Revision ID: b7c1d4e8f902
Revises: c8d4e2a1b907
"""
from alembic import op
import sqlalchemy as sa


revision = "b7c1d4e8f902"
down_revision = "c8d4e2a1b907"
branch_labels = None
depends_on = None


def upgrade():
    conn = op.get_bind()
    rows = conn.execute(sa.text('SELECT id, email FROM "user" WHERE email IS NOT NULL')).fetchall()
    seen = {}
    for user_id, email in rows:
        lowered = email.strip().lower()
        previous = seen.get(lowered)
        if previous and previous != user_id:
            raise RuntimeError(f"cannot lowercase emails: {email!r} collides with an existing account")
        seen[lowered] = user_id
        if lowered != email:
            conn.execute(
                sa.text('UPDATE "user" SET email = :email WHERE id = :id'),
                {"email": lowered, "id": user_id},
            )


def downgrade():
    # Original mixed-case values are not retained.
    pass
