"""an item can belong to several projects, or to none

items.project (one name) becomes the item_projects link table. Existing values are copied over.

Revision ID: 0010
Revises: 0009
"""
from alembic import op
import sqlalchemy as sa

revision = '0010'
down_revision = '0009'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'item_projects',
        sa.Column('item_id', sa.String(20), sa.ForeignKey('items.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('project', sa.String(100), primary_key=True),
    )
    op.create_index('ix_item_projects_project', 'item_projects', [sa.text('lower(project)')])
    op.execute("INSERT INTO item_projects (item_id, project) SELECT id, trim(project) FROM items WHERE project IS NOT NULL AND trim(project) <> ''")
    op.drop_column('items', 'project')


def downgrade() -> None:
    op.add_column('items', sa.Column('project', sa.String(100), nullable=True))
    op.execute("UPDATE items i SET project = (SELECT min(p.project) FROM item_projects p WHERE p.item_id = i.id)")
    op.drop_index('ix_item_projects_project', table_name='item_projects')
    op.drop_table('item_projects')
