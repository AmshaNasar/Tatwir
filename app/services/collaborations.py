"""Collaborations: story sessions, deliverables, approval, ratings (brief §8, §9)."""

import re
import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.errors import ApiError, check_transition, not_found
from app.models import (
    BusinessProfile, Collaboration, ContentPost, Deliverable, Earning, Gig, PortfolioItem, Rating, StorySession,
    StudentProfile, User,
)
from app.services import badges
from app.services.audit import audit
from app.services.common import is_minor, now_utc
from app.services.gigs import set_gig_status
from app.services.notifications import notify_guardian, notify_user

COLLAB_TRANSITIONS: dict[str, set[str]] = {
    "story_session": {"creating", "cancelled"},
    "creating": {"submitted", "cancelled"},
    "submitted": {"changes_requested", "approved", "cancelled", "submitted"},
    "changes_requested": {"submitted", "cancelled"},
}
SESSION_TRANSITIONS: dict[str, set[str]] = {"scheduled": {"completed", "cancelled"}}
DELIVERABLE_TRANSITIONS: dict[str, set[str]] = {"submitted": {"approved", "changes_requested"}}
_ARABIC = re.compile(r"[؀-ۿ]")


def _set_collab(c: Collaboration, target: str) -> None:
    check_transition(COLLAB_TRANSITIONS, c.status, target)
    c.status = target


def for_business(db: Session, business: BusinessProfile, collab_id: uuid.UUID, lock: bool = False) -> Collaboration:
    stmt = select(Collaboration).where(Collaboration.id == collab_id, Collaboration.business_id == business.id)
    c = db.scalars(stmt.with_for_update() if lock else stmt).first()
    if c is None:
        raise not_found("collaboration")
    return c


def for_student(db: Session, student: StudentProfile, collab_id: uuid.UUID, lock: bool = False) -> Collaboration:
    stmt = select(Collaboration).where(Collaboration.id == collab_id, Collaboration.student_id == student.id)
    c = db.scalars(stmt.with_for_update() if lock else stmt).first()
    if c is None:
        raise not_found("collaboration")
    return c


# ------------------------------------------------------------------ story sessions

def schedule_session(db: Session, actor: User, student: StudentProfile, collab_id: uuid.UUID,
                     scheduled_at: datetime, location_text: str, is_public_location: bool,
                     supervisor_name: str | None) -> StorySession:
    c = for_student(db, student, collab_id, lock=True)
    if c.status != "story_session":
        raise ApiError(409, "SESSION_NOT_REQUIRED")
    if db.scalar(select(StorySession.id).where(StorySession.collaboration_id == c.id,
                                               StorySession.status == "scheduled")):
        raise ApiError(409, "SESSION_EXISTS")
    if scheduled_at <= now_utc():
        raise ApiError(422, "SCHEDULE_IN_PAST")
    minor = is_minor(student.date_of_birth)
    # Rule 5: minors meet only in public, with a named supervisor.
    if minor and not (is_public_location and supervisor_name and supervisor_name.strip()):
        raise ApiError(422, "SAFE_MEETING_REQUIRED")
    s = StorySession(collaboration_id=c.id, scheduled_at=scheduled_at, location_text=location_text,
                     is_public_location=is_public_location, supervisor_name=supervisor_name or None,
                     status="scheduled")
    db.add(s)
    db.flush()
    business = db.get(BusinessProfile, c.business_id)
    assert business is not None
    notify_user(db, business.user_id, "story_session.scheduled", session_id=str(s.id),
                scheduled_at=scheduled_at.isoformat())
    if minor:  # rule 7
        notify_guardian(db, student, "guardian.story_session_scheduled",
                        business_name=business.name_en or business.name_ar, scheduled_at=scheduled_at.isoformat(),
                        location=location_text, supervisor=supervisor_name)
    db.commit()
    return s


def _session_for(db: Session, session_id: uuid.UUID, *, business: BusinessProfile | None = None,
                 student: StudentProfile | None = None) -> tuple[StorySession, Collaboration]:
    row = db.execute(
        select(StorySession, Collaboration).join(Collaboration, Collaboration.id == StorySession.collaboration_id)
        .where(StorySession.id == session_id).with_for_update(of=StorySession)
    ).first()
    if row is None:
        raise not_found("story_session")
    s, c = row
    if business is not None and c.business_id != business.id:
        raise not_found("story_session")
    if student is not None and c.student_id != student.id:
        raise not_found("story_session")
    return s, c


def _maybe_complete(db: Session, s: StorySession, c: Collaboration) -> None:
    if s.business_confirmed_at and s.student_submitted_at and s.status == "scheduled":
        check_transition(SESSION_TRANSITIONS, s.status, "completed")
        s.status = "completed"
        if c.status == "story_session":
            _set_collab(c, "creating")
        db.flush()
        badges.after_story_session(db, c.student_id, s.heritage_topics or [])


def business_session_action(db: Session, actor: User, business: BusinessProfile, session_id: uuid.UUID,
                            action: str) -> StorySession:
    s, c = _session_for(db, session_id, business=business)
    if action == "confirm":
        if s.status != "scheduled":
            raise ApiError(409, "INVALID_TRANSITION", current=s.status, target="completed")
        s.business_confirmed_at = s.business_confirmed_at or now_utc()
        _maybe_complete(db, s, c)
    elif action == "cancel":
        check_transition(SESSION_TRANSITIONS, s.status, "cancelled")
        s.status = "cancelled"
    elif action in ("hide_story", "show_story"):
        s.hidden_by_business_at = now_utc() if action == "hide_story" else None
        db.commit()
        return s
    else:
        raise ApiError(422, "VALIDATION_ERROR")
    student_user = db.scalar(select(StudentProfile.user_id).where(StudentProfile.id == c.student_id))
    if student_user:
        key = {"confirm": "story_session.confirmed", "cancel": "story_session.cancelled"}[action]
        notify_user(db, student_user, key, session_id=str(s.id))
    db.commit()
    return s


def student_session_update(db: Session, actor: User, student: StudentProfile, session_id: uuid.UUID,
                           notes_en: str | None, notes_ar: str | None, topics: list[str] | None,
                           cancel: bool = False, share_publicly: bool = False) -> StorySession:
    s, c = _session_for(db, session_id, student=student)
    if cancel:
        check_transition(SESSION_TRANSITIONS, s.status, "cancelled")
        s.status = "cancelled"
        db.commit()
        return s
    if s.status != "scheduled":
        raise ApiError(409, "INVALID_TRANSITION", current=s.status, target="completed")
    if not (notes_en or notes_ar):
        raise ApiError(422, "VALIDATION_ERROR")
    s.notes_en, s.notes_ar = notes_en, notes_ar
    s.heritage_topics = list(dict.fromkeys(topics or []))
    s.shared_publicly = share_publicly
    s.student_submitted_at = now_utc()
    _maybe_complete(db, s, c)
    db.commit()
    return s


# ------------------------------------------------------------------ deliverables

def submit_deliverables(db: Session, actor: User, student: StudentProfile, collab_id: uuid.UUID,
                        items: list[dict]) -> list[Deliverable]:
    c = for_student(db, student, collab_id, lock=True)
    if c.status not in ("creating", "changes_requested", "submitted"):
        raise ApiError(409, "NOT_ALLOWED_IN_STATE", status=c.status)
    created = []
    for it in items:
        d = Deliverable(collaboration_id=c.id, platform=it["platform"], post_url=it["post_url"],
                        caption=it.get("caption"), status="submitted")
        db.add(d)
        created.append(d)
    _set_collab(c, "submitted")
    db.flush()
    biz_user = db.scalar(select(BusinessProfile.user_id).where(BusinessProfile.id == c.business_id))
    if biz_user:
        notify_user(db, biz_user, "deliverables.submitted", collaboration_id=str(c.id))
    db.commit()
    return created


def review_deliverable(db: Session, actor: User, business: BusinessProfile, deliverable_id: uuid.UUID,
                       target: str, feedback: str | None) -> Deliverable:
    row = db.execute(
        select(Deliverable, Collaboration).join(Collaboration, Collaboration.id == Deliverable.collaboration_id)
        .where(Deliverable.id == deliverable_id, Collaboration.business_id == business.id)
        .with_for_update(of=Collaboration)
    ).first()
    if row is None:
        raise not_found("deliverable")
    d, c = row
    if c.status in ("approved", "cancelled"):
        raise ApiError(409, "NOT_ALLOWED_IN_STATE", status=c.status)
    check_transition(DELIVERABLE_TRANSITIONS, d.status, target)
    d.status = target
    d.feedback = feedback
    student_user = db.scalar(select(StudentProfile.user_id).where(StudentProfile.id == c.student_id))
    if target == "changes_requested":
        if c.status == "submitted":
            _set_collab(c, "changes_requested")
        if student_user:
            notify_user(db, student_user, "deliverable.changes_requested", deliverable_id=str(d.id))
    else:
        db.flush()
        still_open = db.scalar(select(Deliverable.id).where(Deliverable.collaboration_id == c.id,
                                                            Deliverable.status == "submitted"))
        if not still_open and c.status == "submitted":
            _approve(db, actor, c)
    db.commit()
    return d


def _approve(db: Session, actor: User, c: Collaboration) -> None:
    """All deliverables approved: fee earning, content posts, portfolio items, ratings open, gig completed."""
    _set_collab(c, "approved")
    c.approved_at = now_utc()
    gig = db.scalars(select(Gig).where(Gig.id == c.gig_id).with_for_update()).first()
    assert gig is not None
    if gig.status == "filled":
        set_gig_status(gig, "completed")
    if gig.fee_aed and Decimal(gig.fee_aed) > 0:
        db.add(Earning(student_id=c.student_id, collaboration_id=c.id, type="gig_fee", amount_aed=gig.fee_aed,
                       status="owed"))
    approved = db.scalars(select(Deliverable).where(Deliverable.collaboration_id == c.id,
                                                    Deliverable.status == "approved")).all()
    for d in approved:
        caption = d.caption or None
        arabic = bool(caption and _ARABIC.search(caption))
        db.add(ContentPost(business_id=c.business_id, student_id=c.student_id, deliverable_id=d.id,
                           platform=d.platform, url=d.post_url, caption_en=None if arabic else caption,
                           caption_ar=caption if arabic else None, posted_at=c.approved_at))
        db.add(PortfolioItem(student_id=c.student_id, title=gig.title_en or gig.title_ar or "Rawi collaboration",
                             url=d.post_url, platform=d.platform, collaboration_id=c.id))
    student_user = db.scalar(select(StudentProfile.user_id).where(StudentProfile.id == c.student_id))
    if student_user:
        notify_user(db, student_user, "collaboration.approved", collaboration_id=str(c.id),
                    fee_aed=str(gig.fee_aed))
    audit(db, actor.id, "collaboration.approved", "collaboration", c.id, {"gig_id": gig.id, "fee_aed": gig.fee_aed})


# ------------------------------------------------------------------ ratings

def rate(db: Session, rater: User, collab: Collaboration, stars: int, comment: str | None) -> Rating:
    if collab.status != "approved":
        raise ApiError(409, "RATING_NOT_OPEN")
    business = db.get(BusinessProfile, collab.business_id)
    student = db.get(StudentProfile, collab.student_id)
    assert business is not None and student is not None
    if rater.id == business.user_id:
        ratee_user, profile_model, profile_id = student.user_id, StudentProfile, student.id
    elif rater.id == student.user_id:
        ratee_user, profile_model, profile_id = business.user_id, BusinessProfile, business.id
    else:  # pragma: no cover - callers scope the collaboration
        raise not_found("collaboration")
    if db.scalar(select(Rating.id).where(Rating.collaboration_id == collab.id, Rating.rater_user_id == rater.id)):
        raise ApiError(409, "ALREADY_RATED")
    r = Rating(collaboration_id=collab.id, rater_user_id=rater.id, ratee_user_id=ratee_user, stars=stars,
               comment=comment)
    db.add(r)
    # Atomic running average.
    db.execute(
        update(profile_model).where(profile_model.id == profile_id).values(
            rating_avg=(profile_model.rating_avg * profile_model.rating_count + stars) / (profile_model.rating_count + 1),
            rating_count=profile_model.rating_count + 1,
        )
    )
    notify_user(db, ratee_user, "rating.received", stars=stars)
    db.commit()
    return r
