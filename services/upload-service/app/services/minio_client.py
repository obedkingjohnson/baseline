"""MinIO S3-compatible object storage client wrapper."""

import io
import uuid
from datetime import timedelta

from minio import Minio
from minio.error import S3Error

from app.config import settings
from services.shared.utils.exceptions import ServiceError, ConfigurationError


class MinioClientError(ServiceError):
    """Raised when a MinIO operation fails."""

    def __init__(self, message: str, operation: str | None = None):
        super().__init__(message)
        self.operation = operation


class MinioClient:
    """Wrapper around the MinIO client for object storage operations."""

    def __init__(
            self,
            endpoint: str | None = None,
            access_key: str | None = None,
            secret_key: str | None = None,
            secure: bool | None = None,
            bucket_name: str | None = None,
    ) -> None:
        self._endpoint = endpoint or settings.minio_endpoint
        self._access_key = access_key or settings.minio_root_user
        self._secret_key = secret_key or settings.minio_root_password
        self._secure = secure if secure is not None else settings.minio_secure
        self._bucket_name = bucket_name or settings.minio_bucket_name
        self._client: Minio | None = None

    def get_client(self) -> Minio:
        if self._client is None:
            try:
                self._client = Minio(
                    endpoint=self._endpoint,
                    access_key=self._access_key,
                    secret_key=self._secret_key,
                    secure=self._secure,
                )
            except Exception as exc:
                raise ConfigurationError(f"Failed to create MinIO client: {exc}")
        return self._client

    def close(self) -> None:
        self._client = None

    def ensure_bucket_exists(self, bucket_name: str | None = None) -> str:
        bucket = bucket_name or self._bucket_name
        client = self.get_client()
        try:
            if not client.bucket_exists(bucket):
                client.make_bucket(bucket)
        except S3Error as exc:
            raise MinioClientError(
                f"Bucket operation failed for '{bucket}': {exc}",
                operation="ensure_bucket_exists",
            )
        return bucket

    def upload_file(
            self,
            file_data: bytes | io.BytesIO,
            object_name: str | None = None,
            bucket_name: str | None = None,
            content_type: str = "application/octet-stream",
            metadata: dict | None = None,
    ) -> str:
        client = self.get_client()
        bucket = self.ensure_bucket_exists(bucket_name)

        if object_name is None:
            object_name = f"{uuid.uuid4()}/data"

        if isinstance(file_data, bytes):
            stream = io.BytesIO(file_data)
            length = len(file_data)
        else:
            stream = file_data
            pos = stream.tell() if hasattr(stream, "tell") else 0
            stream.seek(0, io.SEEK_END)
            length = stream.tell()
            stream.seek(pos)

        try:
            client.put_object(
                bucket_name=bucket,
                object_name=object_name,
                data=stream,
                length=length,
                content_type=content_type,
                metadata=metadata or {},
            )
        except S3Error as exc:
            raise MinioClientError(
                f"Upload failed for '{object_name}': {exc}",
                operation="upload_file",
            )

        return f"{bucket}/{object_name}"

    def download_file(self, object_name: str, bucket_name: str | None = None) -> bytes:
        client = self.get_client()
        bucket = bucket_name or self._bucket_name
        try:
            response = client.get_object(bucket, object_name)
            return response.read()
        except S3Error as exc:
            raise MinioClientError(
                f"Download failed for '{object_name}': {exc}",
                operation="download_file",
            )

    def get_presigned_url(
            self,
            object_name: str,
            bucket_name: str | None = None,
            expiry_seconds: int | None = None,
            method: str = "GET",
    ) -> str:
        client = self.get_client()
        bucket = bucket_name or self._bucket_name
        expiry = expiry_seconds or settings.presigned_url_expiry
        try:
            if method.upper() == "PUT":
                url = client.presigned_put_object(
                    bucket_name=bucket,
                    object_name=object_name,
                    expires=timedelta(seconds=expiry),
                )
            else:
                url = client.presigned_get_object(
                    bucket_name=bucket,
                    object_name=object_name,
                    expires=timedelta(seconds=expiry),
                )
        except S3Error as exc:
            raise MinioClientError(
                f"Presigned URL generation failed for '{object_name}': {exc}",
                operation="get_presigned_url",
            )
        return url

    def delete_file(self, object_name: str, bucket_name: str | None = None) -> None:
        client = self.get_client()
        bucket = bucket_name or self._bucket_name
        try:
            client.remove_object(bucket, object_name)
        except S3Error as exc:
            raise MinioClientError(
                f"Delete failed for '{object_name}': {exc}",
                operation="delete_file",
            )

    def list_objects(self, prefix: str = "", bucket_name: str | None = None, recursive: bool = True) -> list[str]:
        client = self.get_client()
        bucket = bucket_name or self._bucket_name
        try:
            objects = client.list_objects(bucket, prefix=prefix, recursive=recursive)
            return [obj.object_name for obj in objects]
        except S3Error as exc:
            raise MinioClientError(f"List objects failed: {exc}", operation="list_objects")


# ---------------------------------------------------------------------------
# Module-level singleton
# ---------------------------------------------------------------------------

_minio_client: MinioClient | None = None


def get_minio_client() -> MinioClient:
    global _minio_client
    if _minio_client is None:
        _minio_client = MinioClient()
    return _minio_client


def reset_minio_client() -> None:
    global _minio_client
    if _minio_client is not None:
        _minio_client.close()
        _minio_client = None