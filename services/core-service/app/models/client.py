"""Client, BusinessUnit, and SystemGroup models."""

from __future__ import annotations

import enum
from datetime import datetime
from typing import TYPE_CHECKING, List

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Enum,
    ForeignKey,
    String,
    Text,
    text as sql_text,
)
from sqlalchemy.dialects.postgresql import ARRAY, UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from services.shared.models.base import Base, TimestampMixin, UUIDMixin

if TYPE_CHECKING:
    from app.models.asset import Asset
    from app.models.script import Script


class SystemTypeEnum(str, enum.Enum):
    """Enumeration of supported system types."""

    WINDOWS = "windows"
    LINUX = "linux"
    MACOS = "macos"
    NETWORK = "network"
    OTHER = "other"


class Client(UUIDMixin, TimestampMixin, Base):
    """A client / customer organisation in Baseline."""

    __tablename__ = "clients"

    name: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    industry: Mapped[str | None] = mapped_column(String(128), nullable=True)
    contact_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    contact_email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    contact_phone: Mapped[str | None] = mapped_column(String(64), nullable=True)
    address: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    # Zoho CRM sync (BRD 6.5.1): the CRM is the source of truth for the
    # client's WhatsApp number used for targeted alert delivery.
    whatsapp_number: Mapped[str | None] = mapped_column(String(32), nullable=True)
    zoho_account_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    crm_synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    custom_fields: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict, server_default=sql_text("'{}'::json"))
    tags: Mapped[list] = mapped_column(ARRAY(String(64)), nullable=False, default=list, server_default=sql_text("'{}'"))
    default_rulebook_id: Mapped[str | None] = mapped_column(PGUUID(as_uuid=True), nullable=True)
    default_report_template_id: Mapped[str | None] = mapped_column(PGUUID(as_uuid=True), nullable=True)
    # Client data retention (services/shared/client_retention.py): set when
    # the client is deactivated, cleared on restore. The purge job deletes
    # the client and all of its data once purge_after has passed.
    deactivated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    deactivated_by: Mapped[str | None] = mapped_column(PGUUID(as_uuid=True), nullable=True)
    purge_after: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # Relationships
    business_units: Mapped[List["BusinessUnit"]] = relationship(
        "BusinessUnit",
        back_populates="client",
        cascade="all, delete-orphan",
        lazy="selectin",
    )
    scripts: Mapped[List["Script"]] = relationship(
        "Script",
        back_populates="client",
        cascade="all, delete-orphan",
        lazy="selectin",
    )

    def __repr__(self) -> str:
        return f"<Client(id={self.id}, name='{self.name}', active={self.is_active})>"


class BusinessUnit(UUIDMixin, TimestampMixin, Base):
    """A business unit belonging to a Client."""

    __tablename__ = "business_units"

    client_id: Mapped[str] = mapped_column(
        ForeignKey("clients.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Relationships
    client: Mapped["Client"] = relationship("Client", back_populates="business_units")
    system_groups: Mapped[List["SystemGroup"]] = relationship(
        "SystemGroup",
        back_populates="business_unit",
        cascade="all, delete-orphan",
        lazy="selectin",
    )

    def __repr__(self) -> str:
        return f"<BusinessUnit(id={self.id}, name='{self.name}')>"


class SystemGroup(UUIDMixin, TimestampMixin, Base):
    """A system group (logical grouping of assets) under a BusinessUnit."""

    __tablename__ = "system_groups"

    business_unit_id: Mapped[str] = mapped_column(
        ForeignKey("business_units.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    system_type: Mapped[SystemTypeEnum | None] = mapped_column(
        Enum(SystemTypeEnum, name="systemtypeenum"),
        nullable=True,
    )
    description: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Relationships
    business_unit: Mapped["BusinessUnit"] = relationship(
        "BusinessUnit", back_populates="system_groups"
    )
    assets: Mapped[List["Asset"]] = relationship(
        "Asset",
        back_populates="system_group",
        cascade="all, delete-orphan",
        lazy="selectin",
    )

    def __repr__(self) -> str:
        return f"<SystemGroup(id={self.id}, name='{self.name}', type={self.system_type})>"