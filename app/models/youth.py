"""Internships and youth leadership (Youth Ambassadors)."""

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import CheckConstraint, Date, DateTime, ForeignKey, Integer, Numeric, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base, IdTimestampMixin
from app.models.enums import (
    AREAS, FUNDING_SOURCES, INTERNSHIP_STATUSES, INTERNSHIP_TRACKS, LOG_STATUSES, PLACEMENT_STATUSES, str_enum,
)


class Internship(IdTimestampMixin, Base):
    """A placement offered by a business. The organisers approve it and decide who funds the stipend."""

    __tablename__ = "internships"
    __table_args__ = (
        CheckConstraint("title_en IS NOT NULL OR title_ar IS NOT NULL", name="title_pair"),
        CheckConstraint("ends_on >= starts_on", name="dates_ordered"),
        CheckConstraint("seats > 0 AND seats <= 50", name="seats_range"),
        CheckConstraint("hours_per_week > 0 AND hours_per_week <= 40", name="hours_range"),
        CheckConstraint("stipend_aed >= 0", name="stipend_nonneg"),
        CheckConstraint("min_age IS NULL OR (min_age >= 13 AND min_age <= 30)", name="min_age_range"),
    )

    business_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("business_profiles.id", ondelete="CASCADE"), index=True, nullable=False
    )
    title_en: Mapped[str | None] = mapped_column(String(200))
    title_ar: Mapped[str | None] = mapped_column(String(200))
    description_en: Mapped[str | None] = mapped_column(Text)
    description_ar: Mapped[str | None] = mapped_column(Text)
    track: Mapped[str] = mapped_column(str_enum(INTERNSHIP_TRACKS, "track"), nullable=False)
    area: Mapped[str] = mapped_column(str_enum(AREAS, "area"), nullable=False)
    starts_on: Mapped[date] = mapped_column(Date, nullable=False)
    ends_on: Mapped[date] = mapped_column(Date, nullable=False)
    hours_per_week: Mapped[int] = mapped_column(Integer, nullable=False)
    seats: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    stipend_aed: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False, default=0)
    min_age: Mapped[int | None] = mapped_column(Integer)
    supervisor_name: Mapped[str] = mapped_column(String(200), nullable=False)
    # What the business asks for; the organiser sets funding_source when approving.
    funding_requested: Mapped[str] = mapped_column(str_enum(FUNDING_SOURCES, "funding_requested"), nullable=False,
                                                   default="committee")
    funding_source: Mapped[str | None] = mapped_column(str_enum(FUNDING_SOURCES, "funding_source"))
    status: Mapped[str] = mapped_column(str_enum(INTERNSHIP_STATUSES, "status"), nullable=False, default="draft")
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    review_note: Mapped[str | None] = mapped_column(Text)


class InternshipPlacement(IdTimestampMixin, Base):
    """A student's application and, once accepted, their placement."""

    __tablename__ = "internship_placements"
    __table_args__ = (UniqueConstraint("internship_id", "student_id"),)

    internship_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("internships.id", ondelete="CASCADE"), index=True, nullable=False
    )
    student_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("student_profiles.id", ondelete="CASCADE"), index=True, nullable=False
    )
    message: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(str_enum(PLACEMENT_STATUSES, "status"), nullable=False, default="applied")
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completion_note: Mapped[str | None] = mapped_column(Text)
    verified_hours: Mapped[Decimal | None] = mapped_column(Numeric(6, 1))
    # Shares the RAWI-... code space with volunteering certificates; checked at /verify/{code}.
    verification_code: Mapped[str | None] = mapped_column(String(16), unique=True)


class InternshipLog(IdTimestampMixin, Base):
    """Hours an intern worked on a day, and what they did. The business verifies each entry."""

    __tablename__ = "internship_logs"
    __table_args__ = (CheckConstraint("hours > 0 AND hours <= 12", name="hours_range"),)

    placement_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("internship_placements.id", ondelete="CASCADE"), index=True, nullable=False
    )
    work_date: Mapped[date] = mapped_column(Date, nullable=False)
    hours: Mapped[Decimal] = mapped_column(Numeric(4, 1), nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(str_enum(LOG_STATUSES, "status"), nullable=False, default="submitted")
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Ambassador(IdTimestampMixin, Base):
    """A student the organisers appointed to lead young people in an area. Active while ended_at is null."""

    __tablename__ = "ambassadors"

    student_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("student_profiles.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    area: Mapped[str] = mapped_column(str_enum(AREAS, "area"), nullable=False)
    citation_en: Mapped[str | None] = mapped_column(Text)
    citation_ar: Mapped[str | None] = mapped_column(Text)
    appointed_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    appointed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Endorsement(IdTimestampMixin, Base):
    """An ambassador vouching for a student in their area. Businesses see it when choosing students."""

    __tablename__ = "endorsements"
    __table_args__ = (UniqueConstraint("ambassador_id", "student_id"),)

    ambassador_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("ambassadors.id", ondelete="CASCADE"), nullable=False
    )
    student_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("student_profiles.id", ondelete="CASCADE"), index=True, nullable=False
    )
    note: Mapped[str] = mapped_column(String(500), nullable=False)
