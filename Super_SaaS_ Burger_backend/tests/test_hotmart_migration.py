from pathlib import Path
import pytest
import sqlalchemy as sa
from sqlalchemy.orm import Session
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
import app.models
from app.core.database import Base
from app.models.tenant import Tenant
from test_billing_phase2_migrations import config,preserve_logging

def test_hotmart_migration_roundtrip_schema_parity_and_preservation(tmp_path):
    engine=sa.create_engine(f"sqlite:///{tmp_path/'hotmart-migration.db'}")
    Base.metadata.create_all(engine, tables=[t for t in Base.metadata.sorted_tables
        if t.name not in {"order_submissions", "order_outbox", "order_effect_receipts", "customer_email_otps", "customer_email_accounts", "wazza_mcp_credentials", "wazza_mcp_audit_log", "wazza_order_drafts", "wazza_order_mutations", "management_push_devices", "ifood_events", "fiscal_profiles", "ifood_orders", "ifood_connections", "ifood_driver_deliveries", "ifood_auto_accept", "platform_support_notes", "platform_support_cases", "platform_support_case_events", "food99_callback_failures", "merchant_support_reads", "platform_team_members", "platform_team_audit", "native_dispatch_reservations"}])
    with engine.begin() as conn:
        Base.metadata.tables['hotmart_subscriptions'].drop(conn)
        Base.metadata.tables['onboarding_invites'].drop(conn)
        conn.execute(sa.text('DROP INDEX IF EXISTS ix_orders_tenant_customer_email'))
        conn.execute(sa.text('ALTER TABLE orders DROP COLUMN customer_email'))
    with Session(engine) as db,db.begin():db.add(Tenant(id=1,slug='preserve-hotmart'))
    cfg=config(str(engine.url))
    command.stamp(cfg,'20261018_01_native_payments')
    command.upgrade(cfg,'head')
    def include(obj,name,kind,reflected,compared):
        table=obj if kind=='table' else getattr(obj,'table',None)
        return table is None or table.name in {'hotmart_subscriptions','onboarding_invites'}
    with engine.connect() as conn:
        assert compare_metadata(MigrationContext.configure(conn,opts={'include_object':include,'compare_type':True}),Base.metadata)==[]
        assert conn.execute(sa.text('SELECT slug FROM tenants WHERE id=1')).scalar()=='preserve-hotmart'
    command.downgrade(cfg,'20261018_01_native_payments')
    assert 'hotmart_subscriptions' not in sa.inspect(engine).get_table_names()
    command.upgrade(cfg,'head')
    engine.dispose()
