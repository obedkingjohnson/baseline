"""Custom roles with granular permissions (FR-U-005)."""

from __future__ import annotations

from sqlalchemy import String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import ARRAY, UUID
from sqlalchemy.orm import Mapped, mapped_column

from services.shared.models.base import Base, TimestampMixin, UUIDMixin


class CustomRole(UUIDMixin, TimestampMixin, Base):
    """A named permission set. ``client_id`` NULL means it is defined by a
    platform administrator and can be assigned in any client."""

    __tablename__ = "custom_roles"
    __table_args__ = (UniqueConstraint("client_id", "name", name="uq_custom_roles_client_name"),)

    client_id: Mapped[str | None] = mapped_column(UUID(as_uuid=True), nullable=True, index=True)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    permissions: Mapped[list[str]] = mapped_column(ARRAY(String(40)), nullable=False, default=list)
