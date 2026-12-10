import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    Boolean, CheckConstraint, DateTime, ForeignKey, Index, Integer, Numeric, String, Text, UniqueConstraint, text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base, IdTimestampMixin
from app.models.enums import (
    APPLICATION_INITIATORS, APPLICATION_STATUSES, COLLAB_STATUSES, DELIVERABLE_STATUSES, GIG_STATUSES,
    HERITAGE_TOPICS, SESSION_STATUSES, SKILLS, array_subset_check, str_enum,
)


class Gig(IdTimestampMixin, Base):
    __tablename__ = "gigs"
    __table_args__ = (
        CheckConstraint("title_en IS NOT NULL OR title_ar IS NOT NULL", name="title_pair"),
        CheckConstraint("fee_aed >= 0", name="fee_nonneg"),
        CheckConstraint("commission_percent >= 0 AND commission_percent <= 100", name="commission_range"),
        CheckConstraint(array_subset_check("skills_needed", SKILLS), name="skills_valid"),
    )

    business_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("business_profiles.id", ondelete="CASCADE"), index=True, nullable=False
    )
    title_en: Mapped[str | None] = mapped_column(String(200))
    title_ar: Mapped[str | None] = mapped_column(String(200))
    brief_en: Mapped[str | None] = mapped_column(Text)
    brief_ar: Mapped[str | None] = mapped_column(Text)
    deliverables: Mapped[Any] = mapped_column(JSONB, nullable=False, default=list)
    # Not in the brief's column list; needed for the gig board's ?skills= filter.
    skills_needed: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False, default=list)
    fee_aed: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False, default=0)
    commission_percent: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False, default=0)
    deadline: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(str_enum(GIG_STATUSES, "status"), nullable=False, default="draft")
    requires_story_session: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class GigApplication(IdTimestampMixin, Base):
    __tablename__ = "gig_applications"
    __table_args__ = (UniqueConstraint("gig_id", "student_id"),)

    gig_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("gigs.id", ondelete="CASCADE"), nullable=False)
    student_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("student_profiles.id", ondelete="CASCADE"), index=True, nullable=False
    )
    initiated_by: Mapped[str] = mapped_column(str_enum(APPLICATION_INITIATORS, "initiated_by"), nullable=False)
    message: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(str_enum(APPLICATION_STATUSES, "status"), nullable=False, default="pending")


class Collaboration(IdTimestampMixin, Base):
    __tablename__ = "collaborations"
    # One collaboration per gig: a gig is filled by exactly one student.
    __table_args__ = (UniqueConstraint("gig_id"),)

    gig_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("gigs.id", ondelete="CASCADE"), nullable=False)
    business_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("business_profiles.id", ondelete="CASCADE"), index=True, nullable=False
    )
    student_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("student_profiles.id", ondelete="CASCADE"), index=True, nullable=False
    )
    status: Mapped[str] = mapped_column(str_enum(COLLAB_STATUSES, "status"), nullable=False)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class StorySession(IdTimestampMixin, Base):
    __tablename__ = "story_sessions"
    __table_args__ = (
        CheckConstraint(array_subset_check("heritage_topics", HERITAGE_TOPICS), name="topics_valid"),
        Index("ix_story_sessions_public", "status",
              postgresql_where=text("shared_publicly AND hidden_by_business_at IS NULL")),
    )

    collaboration_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("collaborations.id", ondelete="CASCADE"), index=True, nullable=False
    )
    scheduled_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    location_text: Mapped[str] = mapped_column(String(500), nullable=False)
    is_public_location: Mapped[bool] = mapped_column(nullable=False, default=False)
    supervisor_name: Mapped[str | None] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(str_enum(SESSION_STATUSES, "status"), nullable=False, default="scheduled")
    notes_en: Mapped[str | None] = mapped_column(Text)
    notes_ar: Mapped[str | None] = mapped_column(Text)
    heritage_topics: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False, default=list)
    student_submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    business_confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Public in Stories of Al Dhafra once completed, if the student shared it and the business hasn't hidden it.
    shared_publicly: Mapped[bool] = mapped_column(nullable=False, default=False, server_default=text("false"))
    hidden_by_business_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Deliverable(IdTimestampMixin, Base):
    __tablename__ = "deliverables"

    collaboration_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("collaborations.id", ondelete="CASCADE"), index=True, nullable=False
    )
    platform: Mapped[str] = mapped_column(String(32), nullable=False)
    post_url: Mapped[str] = mapped_column(String(500), nullable=False)
    caption: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(
        str_enum(DELIVERABLE_STATUSES, "status"), nullable=False, default="submitted"
    )
    feedback: Mapped[str | None] = mapped_column(Text)


class ContentPost(IdTimestampMixin, Base):
    __tablename__ = "content_posts"

    business_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("business_profiles.id", ondelete="CASCADE"), index=True, nullable=False
    )
    student_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("student_profiles.id", ondelete="CASCADE"), index=True, nullable=False
    )
    deliverable_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("deliverables.id", ondelete="SET NULL"), unique=True
    )
    platform: Mapped[str] = mapped_column(String(32), nullable=False)
    url: Mapped[str] = mapped_column(String(500), nullable=False)
    caption_en: Mapped[str | None] = mapped_column(Text)
    caption_ar: Mapped[str | None] = mapped_column(Text)
    posted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class Rating(IdTimestampMixin, Base):
    __tablename__ = "ratings"
    __table_args__ = (
        UniqueConstraint("collaboration_id", "rater_user_id"),
        CheckConstraint("stars >= 1 AND stars <= 5", name="stars_range"),
    )

    collaboration_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("collaborations.id", ondelete="CASCADE"), nullable=False
    )
    rater_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    ratee_user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    stars: Mapped[int] = mapped_column(Integer, nullable=False)
    comment: Mapped[str | None] = mapped_column(Text)
