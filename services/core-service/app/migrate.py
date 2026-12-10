"""Owner-side migration for core-service: tables, app role and RLS."""

import sys

from sqlalchemy import text

from services.shared import client_retention
from services.shared.migrate import owner_url, run
from services.shared.models.base import Base
from services.shared.rls import column_policy, parent_policy
import app.models  # noqa: F401  (registers the core models on Base)
from app.models.asset import Asset
from app.models.client import BusinessUnit, Client, SystemGroup
from app.models.collection import (
    AssetAgent,
    AssetCollectionSettings,
    CollectionClientSettings,
    CollectionPreference,
    CollectionSample,
    EnrolmentToken,
)
from app.models.script import Script
from app.models.system_type import SystemType, SystemVersion

TABLES = [Client.__table__, BusinessUnit.__table__, SystemGroup.__table__, Asset.__table__,
          Script.__table__, SystemType.__table__, SystemVersion.__table__,
          CollectionClientSettings.__table__, AssetCollectionSettings.__table__, EnrolmentToken.__table__,
          AssetAgent.__table__, CollectionSample.__table__, CollectionPreference.__table__]

POLICIES = [
    column_policy("rulebooks", "client_id", shared_when_null=True),
    column_policy("workspace_report_templates", "client_id", shared_when_null=True),
    column_policy("clients", "id"),
    column_policy("business_units", "client_id"),
    parent_policy("system_groups", "business_unit_id", "business_units"),
    column_policy("assets", "tenant_id"),
    # Scripts without a client are shared reference scripts.
    column_policy("scripts", "client_id", shared_when_null=True),
    column_policy("collection_client_settings", "client_id"),
    column_policy("asset_collection_settings", "client_id"),
    column_policy("enrolment_tokens", "client_id"),
    column_policy("asset_agents", "client_id"),
    column_policy("collection_samples", "client_id"),
    # A platform administrator has no client id. Their preference row is visible
    # through the platform-admin policy. Tenant rows stay on client_id.
    column_policy("collection_preferences", "client_id"),
]


async def schema(engine):
    async with engine.begin() as conn:
        await conn.run_sync(lambda c: Base.metadata.create_all(c, tables=TABLES, checkfirst=True))
        await conn.execute(text(
            "CREATE TABLE IF NOT EXISTS system_settings (key VARCHAR(255) PRIMARY KEY, value TEXT NOT NULL)"))
        # Columns added after the first release (create_all skips existing tables).
        for ddl in (
                    """CREATE TABLE IF NOT EXISTS rulebooks (
                        id UUID PRIMARY KEY,
                        name VARCHAR(200) NOT NULL,
                        platform_default BOOLEAN NOT NULL DEFAULT FALSE,
                        client_id UUID NULL REFERENCES clients(id) ON DELETE CASCADE,
                        definition JSONB NOT NULL DEFAULT '{}'::jsonb,
                        created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
                        updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
                    )""",
                    """CREATE TABLE IF NOT EXISTS workspace_report_templates (
                        id UUID PRIMARY KEY,
                        name VARCHAR(200) NOT NULL,
                        client_id UUID NULL REFERENCES clients(id) ON DELETE CASCADE,
                        is_default BOOLEAN NOT NULL DEFAULT FALSE,
                        definition JSONB NOT NULL DEFAULT '{}'::jsonb,
                        created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
                        updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
                    )""",
                    "ALTER TABLE clients ADD COLUMN IF NOT EXISTS custom_fields JSONB NOT NULL DEFAULT '{}'::jsonb",
                    "ALTER TABLE clients ALTER COLUMN custom_fields SET DEFAULT '{}'::jsonb",
                    "ALTER TABLE clients ADD COLUMN IF NOT EXISTS tags TEXT[] NOT NULL DEFAULT '{}'",
                    "ALTER TABLE clients ALTER COLUMN tags SET DEFAULT '{}'",
                    "ALTER TABLE clients ADD COLUMN IF NOT EXISTS default_rulebook_id UUID NULL",
                    "ALTER TABLE clients ADD COLUMN IF NOT EXISTS default_report_template_id UUID NULL",
                    "ALTER TABLE assets ADD COLUMN IF NOT EXISTS custom_fields JSONB NOT NULL DEFAULT '{}'::jsonb",
                    "ALTER TABLE assets ALTER COLUMN custom_fields SET DEFAULT '{}'::jsonb",
                    "ALTER TABLE assets ADD COLUMN IF NOT EXISTS tags TEXT[] NOT NULL DEFAULT '{}'",
                    "ALTER TABLE assets ALTER COLUMN tags SET DEFAULT '{}'",
                    "ALTER TABLE assets ADD COLUMN IF NOT EXISTS rulebook_id UUID NULL",
                    "ALTER TABLE clients ADD COLUMN IF NOT EXISTS whatsapp_number VARCHAR(32)",
                    "ALTER TABLE clients ADD COLUMN IF NOT EXISTS zoho_account_id VARCHAR(64)",
                    "ALTER TABLE clients ADD COLUMN IF NOT EXISTS crm_synced_at TIMESTAMPTZ",
                    "CREATE INDEX IF NOT EXISTS ix_clients_zoho_account_id ON clients (zoho_account_id)",
                    "ALTER TABLE assets ADD COLUMN IF NOT EXISTS vios_partner_id UUID NULL",
                    "ALTER TABLE assets ADD COLUMN IF NOT EXISTS assessment_inputs JSONB NULL",
                    "ALTER TABLE assets ADD COLUMN IF NOT EXISTS ip_address VARCHAR(255) NULL",
                    "CREATE INDEX IF NOT EXISTS ix_assets_vios_partner_id ON assets (vios_partner_id)",
                    """CREATE TABLE IF NOT EXISTS vios_support_dates (
                        stream VARCHAR(32) PRIMARY KEY,
                        end_of_fix_support DATE NOT NULL,
                        estimated BOOLEAN NOT NULL DEFAULT FALSE
                    )""",
                    """INSERT INTO vios_support_dates (stream, end_of_fix_support, estimated) VALUES
                        ('3.1.4', '2026-04-30', FALSE),
                        ('4.1.0', '2026-11-30', FALSE),
                        ('4.1.1', '2027-12-31', TRUE),
                        ('4.1.2', '2028-12-31', TRUE)
                       ON CONFLICT (stream) DO NOTHING""",
                    "ALTER TABLE collection_client_settings ADD COLUMN IF NOT EXISTS live_enabled BOOLEAN NOT NULL DEFAULT FALSE",
                    "ALTER TABLE collection_client_settings ADD COLUMN IF NOT EXISTS live_interval_seconds INTEGER NOT NULL DEFAULT 15",
                    "ALTER TABLE asset_collection_settings ADD COLUMN IF NOT EXISTS live_mode VARCHAR(16) NOT NULL DEFAULT 'inherit'",
                    *client_retention.CLIENT_COLUMNS_DDL,
                    client_retention.CLIENT_ACTIVE_FUNCTION,
                    *client_retention.CLIENT_ACTIVE_FUNCTION_GRANTS,
                    ):
            await conn.execute(text(ddl))


if __name__ == "__main__":
    sys.exit(run([(owner_url(), schema, POLICIES)]))
