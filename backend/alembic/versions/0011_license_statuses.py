"""Use Active/Inactive for software license status.

Revision ID: 0011
Revises: 0010
"""
from alembic import op

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        UPDATE items
        SET status = CASE WHEN status IN ('Expired', 'Disposed') THEN 'Inactive' ELSE 'Active' END
        WHERE category = 'License'
    """)


def downgrade() -> None:
    op.execute("""
        UPDATE items
        SET status = CASE WHEN status = 'Inactive' THEN 'Expired' ELSE 'Available' END
        WHERE category = 'License'
    """)
