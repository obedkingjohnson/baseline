"""After an analysis, the asset stores the IP address from the latest upload."""
import asyncio
import uuid
from types import SimpleNamespace


CAPTURE = """##### [C50] ifconfig -a
en0: flags=1e084863,814c0<UP,BROADCAST,RUNNING>
	inet 192.168.8.254 netmask 0xffffff00 broadcast 192.168.8.255
lo0: flags=e08084b,c0<UP,LOOPBACK,RUNNING>
	inet 127.0.0.1 netmask 0xff000000
"""


def test_ip_from_parsed_metrics_or_stored_capture():
    from app.services.asset_sync import analysis_ip_address

    stored = SimpleNamespace(parsed_metrics={"ip_address": "10.1.1.1, 10.1.1.2"}, raw_sections={})
    assert analysis_ip_address(stored) == "10.1.1.1, 10.1.1.2"
    older = SimpleNamespace(parsed_metrics={}, raw_sections={"collection": CAPTURE})
    assert analysis_ip_address(older) == "192.168.8.254"
    none = SimpleNamespace(parsed_metrics=None, raw_sections=None)
    assert analysis_ip_address(none) is None


def test_sync_writes_ip_to_the_asset():
    from app.models.output_file import OutputFileAnalysis
    from app.services.asset_sync import sync_asset_from_analysis
    from services.shared import testing
    from services.shared.rls import system_context

    tenant = str(uuid.uuid4())
    asset_id = str(uuid.uuid4())
    testing.owner_sql(
        "INSERT INTO clients (id, name, industry, contact_email, is_active, created_at, updated_at) "
        "VALUES ($1, $2, 'Tech', 'a@example.com', true, now(), now())",
        uuid.UUID(tenant), "Sync " + uuid.uuid4().hex[:6],
    )
    testing.owner_sql(
        "INSERT INTO assets (id, tenant_id, hostname, status, created_at, updated_at) "
        "VALUES ($1, $2, $3, 'UNKNOWN', now(), now())",
        uuid.UUID(asset_id), uuid.UUID(tenant), "sync-" + uuid.uuid4().hex[:6],
    )

    async def run():
        from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

        from app.config import settings

        engine = create_async_engine(settings.database_url)
        try:
            factory = async_sessionmaker(engine, expire_on_commit=False)
            with system_context():
                async with factory() as db:
                    analysis = OutputFileAnalysis(
                        upload_id=uuid.uuid4(),
                        asset_id=uuid.UUID(asset_id),
                        os_type="AIX",
                        parser_used="rulebook_v4.1",
                        parsed_metrics={"date": "2026-12-04T12:00:00+00:00"},
                        raw_sections={"collection": CAPTURE},
                        overall_health_score=80,
                        overall_status="healthy",
                        health_checks=[],
                        status="completed",
                    )
                    await sync_asset_from_analysis(db, analysis)
        finally:
            await engine.dispose()

    asyncio.run(run())
    rows = testing.owner_sql(
        "SELECT ip_address FROM assets WHERE id = $1", uuid.UUID(asset_id), fetch=True,
    )
    assert rows[0][0] == "192.168.8.254"
