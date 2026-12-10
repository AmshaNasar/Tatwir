import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Numeric, String, Text, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base, IdTimestampMixin
from app.models.enums import (
    EARNING_STATUSES, EARNING_TYPES, FUNDING_SOURCES, ORDER_CHANNELS, ORDER_STATUSES, str_enum,
)


class CreatorCode(IdTimestampMixin, Base):
    __tablename__ = "creator_codes"
    __table_args__ = (
        UniqueConstraint("student_id", "business_id"),
        CheckConstraint("code ~ '^[A-Z0-9-]{4,40}$'", name="code_format"),
        CheckConstraint("commission_percent >= 0 AND commission_percent <= 100", name="commission_range"),
    )

    code: Mapped[str] = mapped_column(String(40), unique=True, nullable=False)
    student_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("student_profiles.id", ondelete="CASCADE"), nullable=False
    )
    business_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("business_profiles.id", ondelete="CASCADE"), index=True, nullable=False
    )
    collaboration_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("collaborations.id", ondelete="SET NULL")
    )
    commission_percent: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False, default=0)
    is_active: Mapped[bool] = mapped_column(nullable=False, default=True)


class CodeVisit(IdTimestampMixin, Base):
    __tablename__ = "code_visits"

    creator_code_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("creator_codes.id", ondelete="CASCADE"), index=True, nullable=False
    )
    visited_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    ua_hash: Mapped[str | None] = mapped_column(String(64))
    ip_hash: Mapped[str | None] = mapped_column(String(64))


class Order(IdTimestampMixin, Base):
    __tablename__ = "orders"
    __table_args__ = (CheckConstraint("total_aed >= 0", name="total_nonneg"),)

    business_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("business_profiles.id", ondelete="CASCADE"), index=True, nullable=False
    )
    customer_name: Mapped[str] = mapped_column(String(100), nullable=False)
    customer_phone: Mapped[str] = mapped_column(String(20), nullable=False)
    passport_holder_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("passport_holders.id", ondelete="SET NULL"), index=True
    )
    items: Mapped[Any] = mapped_column(JSONB, nullable=False)
    total_aed: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    creator_code_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("creator_codes.id", ondelete="SET NULL"), index=True
    )
    channel: Mapped[str] = mapped_column(str_enum(ORDER_CHANNELS, "channel"), nullable=False)
    status: Mapped[str] = mapped_column(str_enum(ORDER_STATUSES, "status"), nullable=False, default="pending")
    reference: Mapped[str] = mapped_column(String(16), unique=True, nullable=False)
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Earning(IdTimestampMixin, Base):
    __tablename__ = "earnings"
    __table_args__ = (
        CheckConstraint("amount_aed >= 0", name="amount_nonneg"),
        # At most one commission per order and one fee per collaboration.
        Index("uq_earnings_commission_order", "order_id", unique=True,
              postgresql_where=text("type = 'commission'")),
        Index("uq_earnings_fee_collaboration", "collaboration_id", unique=True,
              postgresql_where=text("type = 'gig_fee'")),
        Index("uq_earnings_stipend_placement", "placement_id", unique=True,
              postgresql_where=text("type = 'stipend'")),
    )

    student_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("student_profiles.id", ondelete="CASCADE"), index=True, nullable=False
    )
    collaboration_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("collaborations.id", ondelete="SET NULL"), index=True
    )
    order_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("orders.id", ondelete="SET NULL"))
    placement_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("internship_placements.id", ondelete="SET NULL"), index=True
    )
    type: Mapped[str] = mapped_column(str_enum(EARNING_TYPES, "type"), nullable=False)
    amount_aed: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    status: Mapped[str] = mapped_column(str_enum(EARNING_STATUSES, "status"), nullable=False, default="owed")
    funding_source: Mapped[str | None] = mapped_column(str_enum(FUNDING_SOURCES, "funding_source"))
    paid_marked_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    note: Mapped[str | None] = mapped_column(Text)
