"""Stories of Al Dhafra: heritage notes from story sessions, shown to the public.

A story is public only when all of these hold:
- the session is completed (the student submitted notes and the business confirmed it happened),
- the student chose to share it (shared_publicly),
- the business hasn't hidden it,
- both accounts are still active.

The student is shown by first name only, and contact details are removed from the text with the
strictest (under-18) redaction rules, whoever wrote it."""

import uuid
from typing import Any

from sqlalchemy import Select, func, or_, select
from sqlalchemy.orm import Session, aliased

from app.models import BusinessProfile, Collaboration, StorySession, StudentProfile, User
from app.services.common import escape_like
from app.services.notifications import first_name
from app.services.safeguarding import redact


def public_stmt() -> Select:
    biz_user = aliased(User)
    stu_user = aliased(User)
    return (
        select(StorySession, BusinessProfile, StudentProfile.full_name)
        .join(Collaboration, Collaboration.id == StorySession.collaboration_id)
        .join(BusinessProfile, BusinessProfile.id == Collaboration.business_id)
        .join(biz_user, biz_user.id == BusinessProfile.user_id)
        .join(StudentProfile, StudentProfile.id == Collaboration.student_id)
        .join(stu_user, stu_user.id == StudentProfile.user_id)
        .where(StorySession.status == "completed", StorySession.shared_publicly.is_(True),
               StorySession.hidden_by_business_at.is_(None),
               biz_user.status == "active", stu_user.status == "active",
               or_(StorySession.notes_en.is_not(None), StorySession.notes_ar.is_not(None)))
    )


def _clean(text: str | None) -> str | None:
    return redact(text, minor=True).text if text else None


def story_out(s: StorySession, b: BusinessProfile, student_name: str) -> dict[str, Any]:
    return {
        "id": s.id,
        "notes_en": _clean(s.notes_en),
        "notes_ar": _clean(s.notes_ar),
        "heritage_topics": s.heritage_topics or [],
        "told_on": s.scheduled_at.date(),
        "creator_first_name": first_name(student_name),
        "business": {"id": b.id, "name_en": b.name_en, "name_ar": b.name_ar, "category": b.category,
                     "area": b.area, "logo_url": b.logo_url, "cover_url": b.cover_url},
    }


def list_public(db: Session, *, topic: str | None = None, area: str | None = None,
                business_id: uuid.UUID | None = None, q: str | None = None,
                page: int = 1, page_size: int = 20) -> dict[str, Any]:
    stmt = public_stmt()
    if topic:
        stmt = stmt.where(StorySession.heritage_topics.any(topic))
    if area:
        stmt = stmt.where(BusinessProfile.area == area)
    if business_id:
        stmt = stmt.where(BusinessProfile.id == business_id)
    if q and q.strip():
        like = f"%{escape_like(q.strip())}%"
        stmt = stmt.where(or_(StorySession.notes_en.ilike(like, escape="\\"),
                              StorySession.notes_ar.ilike(like, escape="\\"),
                              BusinessProfile.name_en.ilike(like, escape="\\"),
                              BusinessProfile.name_ar.ilike(like, escape="\\")))
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.execute(stmt.order_by(StorySession.scheduled_at.desc(), StorySession.id)
                      .offset((page - 1) * page_size).limit(page_size)).all()
    return {"items": [story_out(s, b, n) for s, b, n in rows], "total": total, "page": page, "page_size": page_size}


def topic_counts(db: Session) -> dict[str, int]:
    """How many public stories mention each heritage topic (for the topic filter)."""
    sub = public_stmt().with_only_columns(func.unnest(StorySession.heritage_topics).label("t")).subquery()
    return dict(db.execute(select(sub.c.t, func.count()).group_by(sub.c.t)).all())


def count_for_businesses(db: Session, ids: list[uuid.UUID]) -> dict[uuid.UUID, int]:
    if not ids:
        return {}
    sub = public_stmt().where(BusinessProfile.id.in_(ids)).with_only_columns(
        BusinessProfile.id.label("bid")).subquery()
    return dict(db.execute(select(sub.c.bid, func.count()).group_by(sub.c.bid)).all())
