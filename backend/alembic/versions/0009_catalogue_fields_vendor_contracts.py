"""new item fields, managed lists, vendor contracts

- items: part_no, sub_system, site, lta_ref, support_start, support_vendor, license_key, currency
- an asset keeps its serial number in serial_no; a spare's old "serial_no" was really its part number (moved to part_no);
  a license's old "serial_no" was really its key (moved to license_key, which only admins and inventory managers can see)
- an asset serial number of NA ("none") may repeat, so the unique index now ignores NA
- master_data gets three more lists: subsystems, sites, lta_refs. Locations are now free text (room / rack),
  so each old location's site becomes a Site and is copied onto the items that used it. Old location rows are left in place, unused.
- vendor_contracts + contract_documents: many contracts per vendor, each with its own documents

Revision ID: 0009
Revises: 0008
"""
from alembic import op
import sqlalchemy as sa

revision = '0009'
down_revision = '0008'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # --- item columns ---
    op.add_column('items', sa.Column('part_no', sa.String(length=120), nullable=True))
    op.add_column('items', sa.Column('sub_system', sa.String(length=100), nullable=True))
    op.add_column('items', sa.Column('site', sa.String(length=100), nullable=True))
    op.add_column('items', sa.Column('lta_ref', sa.String(length=100), nullable=True))
    op.add_column('items', sa.Column('support_start', sa.Date(), nullable=True))
    op.add_column('items', sa.Column('support_vendor', sa.String(length=100), nullable=True))
    op.add_column('items', sa.Column('license_key', sa.String(length=200), nullable=True))
    op.add_column('items', sa.Column('currency', sa.String(length=3), server_default=sa.text("'SGD'"), nullable=False))

    # --- serial_no used to hold three different things ---
    op.execute("UPDATE items SET part_no = serial_no, serial_no = NULL WHERE category = 'Spare'")
    op.execute("UPDATE items SET license_key = serial_no, serial_no = NULL WHERE category = 'License'")
    op.drop_index('uq_items_asset_serial', table_name='items')
    op.create_index('uq_items_asset_serial', 'items', ['serial_no'], unique=True,
                    postgresql_where=sa.text("category = 'Asset' AND serial_no IS NOT NULL AND upper(serial_no) <> 'NA'"))

    # --- master data: three new lists ---
    op.drop_constraint('ck_master_kind', 'master_data', type_='check')
    op.create_check_constraint('ck_master_kind', 'master_data', "kind IN ('projects','vendors','locations','departments','subsystems','sites','lta_refs')")
    # Every site named on an old location becomes a Site; items that used the location get that site.
    op.execute("""
        INSERT INTO master_data (kind, name, active, data)
        SELECT 'sites', s.site, true, '{}'::jsonb
        FROM (SELECT DISTINCT btrim(data->>'site') AS site FROM master_data
              WHERE kind = 'locations' AND btrim(coalesce(data->>'site', '')) <> '') s
        WHERE NOT EXISTS (SELECT 1 FROM master_data m WHERE m.kind = 'sites' AND lower(m.name) = lower(s.site))
    """)
    op.execute("""
        UPDATE items i SET site = (
            SELECT m2.name FROM master_data m1
            JOIN master_data m2 ON m2.kind = 'sites' AND lower(m2.name) = lower(btrim(m1.data->>'site'))
            WHERE m1.kind = 'locations' AND lower(m1.name) = lower(btrim(i.location)) LIMIT 1)
        WHERE i.location IS NOT NULL
    """)

    # --- vendor contracts ---
    op.create_table(
        'vendor_contracts',
        sa.Column('id', sa.Integer(), sa.Identity(always=True), primary_key=True),
        sa.Column('vendor_id', sa.Integer(), sa.ForeignKey('master_data.id', ondelete='RESTRICT'), nullable=False),
        sa.Column('ref_no', sa.String(length=100), nullable=False),
        sa.Column('title', sa.String(length=200), nullable=True),
        sa.Column('start_date', sa.Date(), nullable=True),
        sa.Column('end_date', sa.Date(), nullable=True),
        sa.Column('remarks', sa.String(length=1000), nullable=True),
        sa.Column('active', sa.Boolean(), server_default=sa.text('true'), nullable=False),
        sa.Column('created_by', sa.String(length=50), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint('vendor_id', 'ref_no', name='uq_contract_vendor_ref'),
    )
    op.create_index('ix_vendor_contracts_vendor_id', 'vendor_contracts', ['vendor_id'])
    op.create_table(
        'contract_documents',
        sa.Column('id', sa.BigInteger(), sa.Identity(always=True), primary_key=True),
        sa.Column('contract_id', sa.Integer(), sa.ForeignKey('vendor_contracts.id', ondelete='CASCADE'), nullable=False),
        sa.Column('doc_type', sa.String(length=30), nullable=False),
        sa.Column('original_name', sa.String(length=255), nullable=False),
        sa.Column('stored_path', sa.String(length=400), nullable=False, unique=True),
        sa.Column('content_type', sa.String(length=100), nullable=False),
        sa.Column('size_bytes', sa.BigInteger(), nullable=False),
        sa.Column('sha256', sa.String(length=64), nullable=False),
        sa.Column('status', sa.String(length=10), server_default=sa.text("'active'"), nullable=False),
        sa.Column('uploaded_by', sa.String(length=50), nullable=False),
        sa.Column('uploaded_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('deleted_by', sa.String(length=50), nullable=True),
        sa.Column('deleted_at', sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("status IN ('active','deleted')", name='ck_contract_docs_status'),
    )
    op.create_index('ix_contract_documents_contract_id', 'contract_documents', ['contract_id'])


def downgrade() -> None:
    op.drop_table('contract_documents')
    op.drop_table('vendor_contracts')
    op.execute("DELETE FROM master_data WHERE kind IN ('subsystems','sites','lta_refs')")
    op.drop_constraint('ck_master_kind', 'master_data', type_='check')
    op.create_check_constraint('ck_master_kind', 'master_data', "kind IN ('projects','vendors','locations','departments')")
    op.drop_index('uq_items_asset_serial', table_name='items')
    op.execute("UPDATE items SET serial_no = NULL WHERE category = 'Asset' AND upper(serial_no) = 'NA'")
    op.create_index('uq_items_asset_serial', 'items', ['serial_no'], unique=True, postgresql_where=sa.text("category = 'Asset' AND serial_no IS NOT NULL"))
    op.execute("UPDATE items SET serial_no = part_no WHERE category = 'Spare' AND serial_no IS NULL")
    op.execute("UPDATE items SET serial_no = license_key WHERE category = 'License' AND serial_no IS NULL")
    for c in ('currency', 'license_key', 'support_vendor', 'support_start', 'lta_ref', 'site', 'sub_system', 'part_no'):
        op.drop_column('items', c)
