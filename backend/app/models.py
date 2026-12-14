"""ORM models. Structure and integrity constraints only; business rules live in services."""

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    JSON,
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    MetaData,
    String,
    Text,
    TypeDecorator,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def utcnow() -> datetime:
    return datetime.now(UTC)


class UTCDateTime(TypeDecorator[datetime]):
    """Timezone-aware timestamp stored as UTC.

    SQLite has no timezone support, so values are normalized to UTC on the way in and come
    back tagged as UTC. Naive datetimes are rejected to catch bugs early.
    """

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value: datetime | None, dialect: Any) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            raise ValueError("Naive datetime given; use timezone-aware UTC timestamps")
        return value.astimezone(UTC)

    def process_result_value(self, value: datetime | None, dialect: Any) -> datetime | None:
        if value is None:
            return None
        return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


class ResourceType(StrEnum):
    APP = "app"
    GROUP = "group"


class RequestStatus(StrEnum):
    PENDING = "pending"
    DENIED = "denied"
    PROVISIONING = "provisioning"
    PROVISIONED = "provisioned"
    FAILED = "failed"


OPEN_STATUSES = (RequestStatus.PENDING, RequestStatus.PROVISIONING)


def _str_enum(enum_cls: type[StrEnum], name: str) -> Enum:
    # Stored as a short string with a CHECK constraint, not a native enum: portable to
    # SQLite and PostgreSQL, and the stored value is the lowercase contract name.
    return Enum(
        enum_cls,
        name=name,
        native_enum=False,
        create_constraint=True,
        length=20,
        values_callable=lambda e: [m.value for m in e],
    )


# Deterministic constraint names, so migrations can refer to them (needed for SQLite).
NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    okta_id: Mapped[str] = mapped_column(String(64), unique=True)
    email: Mapped[str] = mapped_column(String(320), unique=True)
    display_name: Mapped[str] = mapped_column(String(200))
    is_approver: Mapped[bool] = mapped_column(default=False, server_default=text("0"))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    # lazy="raise": async code must load relationships explicitly (selectinload), and a
    # forgotten load fails loudly instead of with an obscure greenlet error.
    requests: Mapped[list["AccessRequest"]] = relationship(
        back_populates="requester", foreign_keys="AccessRequest.requester_id", lazy="raise"
    )


class Resource(Base):
    __tablename__ = "resources"

    id: Mapped[int] = mapped_column(primary_key=True)
    okta_id: Mapped[str] = mapped_column(String(64), unique=True)
    type: Mapped[ResourceType] = mapped_column(_str_enum(ResourceType, "resource_type"))
    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default="", server_default="")
    active: Mapped[bool] = mapped_column(default=True, server_default=text("1"))


class AccessRequest(Base):
    __tablename__ = "access_requests"
    __table_args__ = (
        # One open request per user and resource, enforced by the database (D-005).
        Index(
            "uq_access_requests_open_per_user_resource",
            "requester_id",
            "resource_id",
            unique=True,
            sqlite_where=text("status IN ('pending', 'provisioning')"),
            postgresql_where=text("status IN ('pending', 'provisioning')"),
        ),
        Index("ix_access_requests_status", "status"),
        CheckConstraint("provisioning_attempts >= 0", name="attempts_non_negative"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    requester_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    resource_id: Mapped[int] = mapped_column(ForeignKey("resources.id", ondelete="RESTRICT"))
    approver_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    status: Mapped[RequestStatus] = mapped_column(
        _str_enum(RequestStatus, "request_status"),
        default=RequestStatus.PENDING,
        server_default=RequestStatus.PENDING.value,
    )
    justification: Mapped[str] = mapped_column(Text)
    decision_note: Mapped[str | None] = mapped_column(Text)
    failure_reason: Mapped[str | None] = mapped_column(Text)
    provisioning_attempts: Mapped[int] = mapped_column(default=0, server_default=text("0"))
    provisioning_started_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    requested_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    decided_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    provisioned_at: Mapped[datetime | None] = mapped_column(UTCDateTime)

    requester: Mapped[User] = relationship(
        back_populates="requests", foreign_keys=[requester_id], lazy="raise"
    )
    approver: Mapped[User | None] = relationship(foreign_keys=[approver_id], lazy="raise")
    resource: Mapped[Resource] = relationship(lazy="raise")
    audit_events: Mapped[list["AuditEvent"]] = relationship(
        back_populates="request", order_by="AuditEvent.id", lazy="raise"
    )


class AuditEvent(Base):
    """Append-only record of what happened to a request. No code path updates or deletes it."""

    __tablename__ = "audit_events"
    __table_args__ = (Index("ix_audit_events_request_id", "request_id", "id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    request_id: Mapped[int] = mapped_column(ForeignKey("access_requests.id", ondelete="RESTRICT"))
    actor_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    event_type: Mapped[str] = mapped_column(String(64))
    detail: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    request: Mapped[AccessRequest] = relationship(back_populates="audit_events", lazy="raise")
    actor: Mapped[User | None] = relationship(lazy="raise")


__all__ = [
    "OPEN_STATUSES",
    "AccessRequest",
    "AuditEvent",
    "Base",
    "RequestStatus",
    "Resource",
    "ResourceType",
    "User",
    "utcnow",
]
