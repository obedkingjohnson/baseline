"""System type and version models  -  the managed replacement for the
previously hardcoded SYSTEM_TYPE_MAP (ClientDetail.tsx) and SYSTEM_TYPES
(Scripts.tsx) arrays. A SystemType (e.g. "RHEL") owns one or more
SystemVersion rows (e.g. "RHEL 7", "RHEL 8", "RHEL 9") used to populate
the OS-version dropdown when registering an asset.
"""

from __future__ import annotations

from typing import List

from sqlalchemy import Boolean, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from services.shared.models.base import Base, TimestampMixin, UUIDMixin


class SystemType(UUIDMixin, TimestampMixin, Base):
    """A managed system type, e.g. 'RHEL', 'AIX', 'SAN_EMC', 'Network'."""

    __tablename__ = "system_types"

    # Stable key used as the actual value stored on Script.system_type and
    # matched against Asset.os_version  -  must stay unique so nothing
    # existing (scripts already tagged 'RHEL', etc.) silently breaks.
    code: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, index=True)
    label: Mapped[str] = mapped_column(String(255), nullable=False)  # e.g. "Red Hat Enterprise Linux"

    # Broad classification written to Asset.system_type (linux/other/network
    # today  -  matches the "enum" field of the old SYSTEM_TYPE_MAP).
    category: Mapped[str] = mapped_column(String(32), nullable=False, default="other")

    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    versions: Mapped[List["SystemVersion"]] = relationship(
        "SystemVersion",
        back_populates="system_type",
        cascade="all, delete-orphan",
        order_by="SystemVersion.sort_order",
    )

    def __repr__(self) -> str:
        return f"<SystemType(id={self.id}, code='{self.code}', versions={len(self.versions)})>"


class SystemVersion(UUIDMixin, TimestampMixin, Base):
    """A specific version under a SystemType, e.g. 'RHEL 8', 'AIX 7.2'."""

    __tablename__ = "system_versions"

    system_type_id: Mapped[str] = mapped_column(
        ForeignKey("system_types.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    # Full display/stored label, e.g. "RHEL 8"  -  this is what gets written
    # directly into Asset.os_version, same as the old hardcoded strings.
    label: Mapped[str] = mapped_column(String(128), nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    system_type: Mapped["SystemType"] = relationship("SystemType", back_populates="versions")

    def __repr__(self) -> str:
        return f"<SystemVersion(id={self.id}, label='{self.label}')>"