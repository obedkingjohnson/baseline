"""AuditLog SQLAlchemy model with PostgreSQL partitioning."""

import enum
from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import ForeignKey, DateTime, Enum, Index, Integer, String, Text, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from services.shared.models.base import Base

if TYPE_CHECKING:
    from app.models.user import User


class AuditAction(str, enum.Enum):
    """Enumeration of auditable actions."""

    LOGIN = "login"
    LOGOUT = "logout"
    CREATE = "create"
    UPDATE = "update"
    DELETE = "delete"
    VIEW = "view"
    EXPORT = "export"
    MFA_VERIFY = "mfa_verify"


class AuditLog(Base):
    """Audit log entry with PostgreSQL range partitioning on created_at.

    Requires manual partition creation, e.g.:
        CREATE TABLE audit_log_y2024m01 PARTITION OF audit_logs
        FOR VALUES FROM ('2024-01-01') TO ('2024-02-01');
    """

    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
        autoincrement=True,
    )
    user_id: Mapped[str | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    user_email: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
        index=True,
    )
    action: Mapped[AuditAction] = mapped_column(
        Enum(AuditAction, name="audit_action_enum"),
        nullable=False,
        index=True,
    )
    resource_type: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
        index=True,
    )
    resource_id: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
    )
    tenant_id: Mapped[str | None] = mapped_column(
        UUID(as_uuid=True),
        nullable=True,
        index=True,
    )
    details: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB,
        nullable=True,
        default=dict,
    )
    ip_address: Mapped[str | None] = mapped_column(
        String(45),
        nullable=True,
    )
    user_agent: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=text("NOW()"),
        primary_key=True,
    )

    # Relationship
    user: Mapped["User | None"] = relationship(
        "User",
        back_populates="audit_logs",
        lazy="selectin",
    )

    __table_args__ = (
        # Composite index for common query patterns
        Index(
            "ix_audit_logs_tenant_action_created",
            "tenant_id",
            "action",
            "created_at",
        ),
        # PostgreSQL PARTITION BY RANGE on created_at
        {
            "postgresql_partition_by": "RANGE (created_at)",
        },
    )

    def __repr__(self) -> str:
        return (
            f"<AuditLog(id={self.id}, action={self.action}, "
            f"user_email={self.user_email}, created_at={self.created_at})>"
        )
