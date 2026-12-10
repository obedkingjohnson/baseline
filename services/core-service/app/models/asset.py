"""Asset model representing a monitored system/endpoint."""

from __future__ import annotations

import enum
import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    JSON,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Integer,
    SmallInteger,
    String,
    text as sql_text,
)
from sqlalchemy.dialects.postgresql import ARRAY, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from services.shared.models.base import Base, TenantMixin, TimestampMixin, UUIDMixin

if TYPE_CHECKING:
    from app.models.client import SystemGroup


class AssetStatus(str, enum.Enum):
    """Operational status of an asset."""

    ONLINE = "online"
    OFFLINE = "offline"
    WARNING = "warning"
    CRITICAL = "critical"
    MAINTENANCE = "maintenance"
    UNKNOWN = "unknown"


class SystemTypeEnum(str, enum.Enum):
    """Enumeration of supported system types (mirrored from client)."""

    WINDOWS = "windows"
    LINUX = "linux"
    MACOS = "macos"
    NETWORK = "network"
    OTHER = "other"


class Asset(UUIDMixin, TimestampMixin, TenantMixin, Base):
    """A monitored asset (server, workstation, network device, etc.)."""

    __tablename__ = "assets"

    system_group_id: Mapped[str | None] = mapped_column(
        ForeignKey("system_groups.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    hostname: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    machine_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    mac_address: Mapped[str | None] = mapped_column(String(32), nullable=True)
    # IPv4 addresses read from the latest uploaded capture, primary first,
    # comma separated. Null until a capture that contains one is analysed.
    ip_address: Mapped[str | None] = mapped_column(String(255), nullable=True)
    os_version: Mapped[str | None] = mapped_column(String(255), nullable=True)
    system_type: Mapped[SystemTypeEnum | None] = mapped_column(
        Enum(SystemTypeEnum, name="asset_systemtypeenum"),
        nullable=True,
    )
    cpu_cores: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    memory_gb: Mapped[int | None] = mapped_column(Integer, nullable=True)
    disk_gb: Mapped[int | None] = mapped_column(Integer, nullable=True)
    health_score: Mapped[float | None] = mapped_column(
        Float, default=100.0, nullable=True
    )
    last_check: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    status: Mapped[AssetStatus] = mapped_column(
        Enum(AssetStatus, name="assetstatus"),
        default=AssetStatus.UNKNOWN,
        nullable=False,
    )
    custom_attributes: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    # The other VIOS in a redundant pair. Checks that compare the pair read it.
    vios_partner_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("assets.id", ondelete="SET NULL"), nullable=True,
    )
    # Per-asset site inputs (recommended OS, security profile, regulated flag, ...).
    # Null means "use the platform defaults".
    assessment_inputs: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    custom_fields: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict, server_default=sql_text("'{}'::json"))
    tags: Mapped[list] = mapped_column(ARRAY(String(64)), nullable=False, default=list, server_default=sql_text("'{}'"))
    rulebook_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)

    # Relationships
    system_group: Mapped["SystemGroup"] = relationship(
        "SystemGroup", back_populates="assets"
    )

    def __repr__(self) -> str:
        return (
            f"<Asset(id={self.id}, hostname='{self.hostname}', "
            f"status={self.status.value}, health={self.health_score})>"
        )
