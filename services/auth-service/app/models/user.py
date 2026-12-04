"""User SQLAlchemy model for auth-service."""

import enum
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, DateTime, Enum, ForeignKey, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from services.shared.models.base import Base, TimestampMixin, UUIDMixin

if TYPE_CHECKING:
    from app.models.audit import AuditLog
    from app.models.role import CustomRole


class RoleEnum(str, enum.Enum):
    """User role enumeration."""

    PLATFORM_ADMIN = "PLATFORM_ADMIN"
    CLIENT_ADMIN = "CLIENT_ADMIN"
    OPERATOR = "OPERATOR"
    READ_ONLY = "READ_ONLY"
    AUDITOR = "AUDITOR"


class User(UUIDMixin, TimestampMixin, Base):
    """User model with RBAC, MFA, and tenant support."""

    __tablename__ = "users"

    email: Mapped[str] = mapped_column(
        String(255),
        unique=True,
        nullable=False,
        index=True,
        comment="Unique email address used for login",
    )
    hashed_password: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        comment="Argon2 hashed password",
    )
    must_change_password: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        comment="True until the user has set their own password (forced on first login, whether via password or SSO)",
    )
    full_name: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
        comment="Full display name of the user",
    )
    phone: Mapped[str | None] = mapped_column(
        String(20),
        nullable=True,
        comment="Phone number in international format",
    )
    job_title: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
        comment="User job title",
    )
    role: Mapped[RoleEnum] = mapped_column(
        Enum(RoleEnum, name="user_role_enum", values_callable=lambda x: [e.value for e in x]),
        nullable=False,
        default=RoleEnum.READ_ONLY,
        comment="RBAC role for the user",
    )
    client_id: Mapped[str | None] = mapped_column(
        UUID(as_uuid=True),
        nullable=True,
        index=True,
        comment="Client ID for multi-tenant scoping",
    )
    mfa_secret_encrypted: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
        comment="Encrypted TOTP secret for MFA",
    )
    mfa_enabled: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        comment="Whether MFA is currently enabled for the user",
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        comment="Soft-delete flag; False means deactivated",
    )
    last_login: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        comment="Timestamp of the most recent successful login",
    )

    password_changed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        comment="When the password was last set; drives password expiry",
    )

    custom_role_id: Mapped[str | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("custom_roles.id", ondelete="SET NULL"),
        nullable=True,
        comment="Optional custom role narrowing the built-in role (FR-U-005)",
    )

    # Relationships
    custom_role: Mapped["CustomRole | None"] = relationship("CustomRole", lazy="selectin")
    audit_logs: Mapped[list["AuditLog"]] = relationship(
        "AuditLog",
        back_populates="user",
        lazy="selectin",
    )

    def __repr__(self) -> str:
        return f"<User(id={self.id}, email={self.email}, role={self.role}, active={self.is_active})>"