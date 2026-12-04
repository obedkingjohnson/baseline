"""Business logic for Script CRUD and MinIO storage operations."""

from __future__ import annotations

import hashlib
from datetime import datetime, timezone, timedelta
from typing import Optional


from minio import Minio
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.script import Script
from app.schemas.script import ScriptCreate, ScriptUpdate
from services.shared.utils.exceptions import NotFoundError, StorageError
from services.shared.utils.pagination import PaginatedResponse, PaginationParams


class ScriptService:
    """Encapsulates script storage metadata + MinIO interactions."""

    def __init__(
            self,
            session: AsyncSession,
            minio_client: Minio,
            bucket: str = "baseline-scripts",
    ):
        self.session = session
        self.minio = minio_client
        self.bucket = bucket

    # ------------------------------------------------------------------
    # CRUD
    # ------------------------------------------------------------------
    async def list_scripts(
            self,
            pagination: PaginationParams,
            client_id: Optional[str] = None,
            system_type: Optional[str] = None,
            is_active: Optional[bool] = None,
            include_shared: bool = False,
    ) -> PaginatedResponse[Script]:
        """Return a paginated, filterable list of scripts.

        include_shared adds scripts assigned to All Clients (client_id NULL)
        to a client filter.
        """
        stmt = select(Script).order_by(Script.name)
        count_stmt = select(func.count()).select_from(Script)

        conditions = []
        if client_id and include_shared:
            conditions.append(or_(Script.client_id == client_id, Script.client_id.is_(None)))
        elif client_id:
            conditions.append(Script.client_id == client_id)
        if system_type:
            conditions.append(Script.system_type == system_type)
        if is_active is not None:
            conditions.append(Script.is_active.is_(is_active))

        if conditions:
            stmt = stmt.where(*conditions)
            count_stmt = count_stmt.where(*conditions)

        total_result = await self.session.execute(count_stmt)
        total = total_result.scalar() or 0

        stmt = stmt.offset(pagination.offset).limit(pagination.page_size)
        result = await self.session.execute(stmt)
        items = result.scalars().all()

        return PaginatedResponse(
            items=list(items),
            total=total,
            page=pagination.page,
            page_size=pagination.page_size,
            pages=(total + pagination.page_size - 1)
        )

    async def get_script(self, script_id: str) -> Script:
        """Fetch a script by UUID."""
        result = await self.session.execute(
            select(Script).where(Script.id == script_id)
        )
        script = result.scalar_one_or_none()
        if script is None:
            raise NotFoundError(resource="Script", identifier=script_id)
        return script

    async def create_script(
            self,
            data: ScriptCreate,
            uploaded_by: Optional[str] = None,
    ) -> Script:
        """Persist a new script record (metadata only; file handled separately)."""
        script = Script(
            **data.model_dump(exclude_unset=True),
            uploaded_by=uploaded_by,
        )
        self.session.add(script)
        await self.session.commit()
        await self.session.refresh(script)
        return script

    async def update_script(
            self, script_id: str, data: ScriptUpdate
    ) -> Script:
        """Update script metadata."""
        script = await self.get_script(script_id)
        for field, value in data.model_dump(exclude_unset=True).items():
            setattr(script, field, value)
        await self.session.commit()
        await self.session.refresh(script)
        return script

    async def deprecate_script(self, script_id: str) -> Script:
        """Soft-deprecate a script by setting is_active=False."""
        script = await self.get_script(script_id)
        script.is_active = False
        await self.session.commit()
        await self.session.refresh(script)
        return script

    # ------------------------------------------------------------------
    # MinIO helpers
    # ------------------------------------------------------------------
    def generate_minio_path(
            self, script_name: str, version: str, extension: str = "ps1"
    ) -> str:
        """Generate a deterministic MinIO object path."""
        ts = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
        safe_name = script_name.replace(" ", "_").lower()
        return f"scripts/{safe_name}/v{version}/{safe_name}_{ts}.{extension}"

    async def upload_file(
            self,
            file_data: bytes,
            object_name: str,
            content_type: str = "application/octet-stream",
    ) -> None:
        """Upload file bytes to MinIO.

        `object_name` here comes from generate_minio_path(), which
        prefixes the key with the bucket name (e.g. "scripts/foo/v1/...")
        so it can be stored in the DB as a "bucket/key"-style minio_path.
        MinIO's actual object key must NOT repeat the bucket name  -  doing
        so previously wrote objects to a nested "scripts/scripts/..." path
        that download_script() could never find (it correctly strips only
        one bucket-name prefix when parsing minio_path back apart).
        """
        from io import BytesIO

        prefix = f"{self.bucket}/"
        key = object_name[len(prefix):] if object_name.startswith(prefix) else object_name

        try:
            self.minio.put_object(
                bucket_name=self.bucket,
                object_name=key,
                data=BytesIO(file_data),
                length=len(file_data),
                content_type=content_type,
            )
        except Exception as exc:
            raise StorageError(
                message=f"Failed to upload script to MinIO: {exc}"
            ) from exc

    def download_file(self, bucket: str, object_name: str) -> tuple[bytes, str]:
        """Download a file from MinIO and return its bytes and content type."""
        try:
            response = self.minio.get_object(bucket_name=bucket, object_name=object_name)
            data = response.read()
            content_type = response.headers.get("Content-Type", "application/octet-stream")
            response.close()
            response.release_conn()
            return data, content_type
        except Exception as exc:
            raise StorageError(message=f"Failed to download file: {exc}") from exc

    def get_presigned_download_url(
            self, object_name: str, expiry_seconds: int = 3600
    ) -> str:
        """Generate a presigned URL using internal MinIO, rewrite host for public access."""
        try:
            url = self.minio.presigned_get_object(
                bucket_name=self.bucket,
                object_name=object_name,
                expires=timedelta(seconds=expiry_seconds),
            )
            # Rewrite internal URL to public nginx proxy
            url = url.replace("http://minio:9000", "https://baseline.example.com/minio")
            return url
        except Exception as exc:
            raise StorageError(
                message=f"Failed to generate presigned URL: {exc}"
            ) from exc

    @staticmethod
    def compute_checksum(file_data: bytes) -> str:
        """Compute SHA-256 checksum of file contents."""
        return hashlib.sha256(file_data).hexdigest()