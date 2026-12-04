"""Script model for deployable monitoring/maintenance scripts."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import Boolean, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from services.shared.models.base import Base, TimestampMixin, UUIDMixin

if TYPE_CHECKING:
    from app.models.client import Client


class Script(UUIDMixin, TimestampMixin, Base):
    """A deployable script (PowerShell, Bash, Python, etc.)."""

    __tablename__ = "scripts"

    client_id: Mapped[str | None] = mapped_column(
        ForeignKey("clients.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    version: Mapped[str] = mapped_column(String(32), default="1.0.0", nullable=False)
    system_type: Mapped[str | None] = mapped_column(
        String(64), nullable=True
    )  # windows, linux, macos, etc.
    # The target OS/platform *version* (e.g. "RHEL 8"), distinct from
    # `version` above (the script's own semver). Sourced from the managed
    # Systems page's version list rather than free text.
    system_version: Mapped[str | None] = mapped_column(String(128), nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    minio_path: Mapped[str] = mapped_column(String(512), nullable=False, unique=True)
    checksum: Mapped[str | None] = mapped_column(String(128), nullable=True)
    uploaded_by: Mapped[str | None] = mapped_column(
        String(36), nullable=True
    )  # user UUID
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    # Relationships
    client: Mapped["Client"] = relationship("Client", back_populates="scripts")

    def __repr__(self) -> str:
        return (
            f"<Script(id={self.id}, name='{self.name}', "
            f"version='{self.version}', active={self.is_active})>"
        )