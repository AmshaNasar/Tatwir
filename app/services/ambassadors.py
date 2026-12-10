"""Youth Ambassadors: students the organisers appoint to lead young people in their area.

An ambassador can:
- see the students in their area and what each has done (gigs, stories, volunteering, internships),
- endorse students, which businesses see when choosing who to work with,
- follow the interns placed in their area, to mentor them.

Ambassadors never see other students' contact details, date of birth or guardian details. The public
Youth page shows ambassadors by first name only."""

import uuid
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.errors import ApiError, not_found
from app.models import (
    Ambassador, BusinessProfile, Collaboration, Endorsement, Internship, InternshipLog, InternshipPlacement,
    StorySession, StudentProfile, User, VolunteerSignup,
)
from app.services.audit import audit
from app.services.common import dubai_today, is_minor, now_utc
from app.services.notifications import first_name, notify_guardian, notify_user


def active_for(db: Session, student: StudentProfile) -> Ambassador | None:
    return db.scalar(select(Ambassador).where(Ambassador.student_id == student.id, Ambassador.ended_at.is_(None)))


def require(db: Session, student: StudentProfile) -> Ambassador:
    a = active_for(db, student)
    if a is None:
        raise ApiError(403, "AMBASSADOR_ONLY")
    return a


# ------------------------------------------------------------------ stats

def _stats(db: Session, ids: list[uuid.UUID]) -> dict[uuid.UUID, dict[str, Any]]:
    if not ids:
        return {}

    def counts(stmt) -> dict:
        return dict(db.execute(stmt).all())

    gigs = counts(select(Collaboration.student_id, func.count()).where(
        Collaboration.student_id.in_(ids), Collaboration.status == "approved").group_by(Collaboration.student_id))
    stories = counts(select(Collaboration.student_id, func.count())
                     .join(StorySession, StorySession.collaboration_id == Collaboration.id)
                     .where(Collaboration.student_id.in_(ids), StorySession.status == "completed")
                     .group_by(Collaboration.student_id))
    hours = counts(select(VolunteerSignup.student_id, func.sum(VolunteerSignup.hours)).where(
        VolunteerSignup.student_id.in_(ids), VolunteerSignup.status == "attended",
        VolunteerSignup.verified_at.is_not(None)).group_by(VolunteerSignup.student_id))
    interning = counts(select(InternshipPlacement.student_id, func.count()).where(
        InternshipPlacement.student_id.in_(ids), InternshipPlacement.status == "active")
        .group_by(InternshipPlacement.student_id))
    interned = counts(select(InternshipPlacement.student_id, func.count()).where(
        InternshipPlacement.student_id.in_(ids), InternshipPlacement.status == "completed")
        .group_by(InternshipPlacement.student_id))
    return {i: {"gigs_completed": gigs.get(i, 0), "stories_recorded": stories.get(i, 0),
                "volunteer_hours": hours.get(i) or Decimal("0"), "internships_active": interning.get(i, 0),
                "internships_completed": interned.get(i, 0)} for i in ids}


# ------------------------------------------------------------------ the ambassador's own views

def overview(db: Session, student: StudentProfile) -> dict[str, Any]:
    a = active_for(db, student)
    if a is None:
        return {"ambassador": None}
    given = db.scalar(select(func.count()).select_from(Endorsement).where(Endorsement.ambassador_id == a.id)) or 0
    return {"ambassador": {"id": a.id, "area": a.area, "citation_en": a.citation_en, "citation_ar": a.citation_ar,
                           "appointed_at": a.appointed_at, "endorsements_given": given}}


def area_students(db: Session, student: StudentProfile) -> list[dict[str, Any]]:
    a = require(db, student)
    rows = db.scalars(
        select(StudentProfile).join(User, User.id == StudentProfile.user_id)
        .where(StudentProfile.home_area == a.area, User.status == "active", StudentProfile.id != student.id)
        .order_by(StudentProfile.full_name)
    ).all()
    stats = _stats(db, [s.id for s in rows])
    mine = dict(db.execute(select(Endorsement.student_id, Endorsement.note)
                           .where(Endorsement.ambassador_id == a.id)).all())
    return [{"id": s.id, "full_name": s.full_name, "education_level": s.education_level,
             "institution_name": s.institution_name, "skills": s.skills, "rating_avg": s.rating_avg,
             "is_minor": is_minor(s.date_of_birth), "joined": s.created_at, **stats[s.id],
             "endorsed": s.id in mine, "my_endorsement": mine.get(s.id)} for s in rows]


def area_interns(db: Session, student: StudentProfile) -> list[dict[str, Any]]:
    """Active and recent placements in the ambassador's area, to mentor (read-only)."""
    a = require(db, student)
    rows = db.execute(
        select(InternshipPlacement, Internship, BusinessProfile, StudentProfile)
        .join(Internship, Internship.id == InternshipPlacement.internship_id)
        .join(BusinessProfile, BusinessProfile.id == Internship.business_id)
        .join(StudentProfile, StudentProfile.id == InternshipPlacement.student_id)
        .where(Internship.area == a.area, InternshipPlacement.status.in_(("active", "completed")))
        .order_by(InternshipPlacement.status, Internship.ends_on)
    ).all()
    out = []
    for p, i, b, s in rows:
        last = db.scalar(select(func.max(InternshipLog.work_date)).where(InternshipLog.placement_id == p.id))
        verified = db.scalar(select(func.coalesce(func.sum(InternshipLog.hours), 0)).where(
            InternshipLog.placement_id == p.id, InternshipLog.status == "verified"))
        out.append({"placement_id": p.id, "status": p.status, "intern_name": s.full_name,
                    "internship_title_en": i.title_en, "internship_title_ar": i.title_ar, "track": i.track,
                    "business_name_en": b.name_en, "starts_on": i.starts_on, "ends_on": i.ends_on,
                    "hours_per_week": i.hours_per_week, "hours_verified": verified, "last_log": last,
                    "needs_check_in": p.status == "active" and (last is None or (dubai_today() - last).days > 7)})
    return out


def endorse(db: Session, actor: User, student: StudentProfile, target_id: uuid.UUID, note: str) -> Endorsement:
    a = require(db, student)
    if target_id == student.id:
        raise ApiError(409, "CANNOT_MODIFY_SELF")
    target = db.scalars(select(StudentProfile).join(User, User.id == StudentProfile.user_id)
                        .where(StudentProfile.id == target_id, User.status == "active")).first()
    if target is None:
        raise not_found("student")
    if target.home_area != a.area:
        raise ApiError(409, "OUTSIDE_AMBASSADOR_AREA")
    e = db.scalar(select(Endorsement).where(Endorsement.ambassador_id == a.id, Endorsement.student_id == target.id))
    if e is None:
        e = Endorsement(ambassador_id=a.id, student_id=target.id, note=note)
        db.add(e)
        notify_user(db, target.user_id, "endorsement.received", ambassador=first_name(student.full_name))
    else:
        e.note = note
    db.commit()
    return e


def unendorse(db: Session, student: StudentProfile, target_id: uuid.UUID) -> None:
    a = require(db, student)
    e = db.scalar(select(Endorsement).where(Endorsement.ambassador_id == a.id, Endorsement.student_id == target_id))
    if e is not None:
        db.delete(e)
    db.commit()


# ------------------------------------------------------------------ organiser

def list_all(db: Session, include_ended: bool = False) -> list[dict[str, Any]]:
    stmt = select(Ambassador, StudentProfile).join(StudentProfile, StudentProfile.id == Ambassador.student_id)
    if not include_ended:
        stmt = stmt.where(Ambassador.ended_at.is_(None))
    rows = db.execute(stmt.order_by(Ambassador.area, Ambassador.appointed_at)).all()
    stats = _stats(db, [s.id for _, s in rows])
    given = dict(db.execute(select(Endorsement.ambassador_id, func.count()).group_by(Endorsement.ambassador_id)).all())
    return [{"id": a.id, "student_id": s.id, "full_name": s.full_name, "area": a.area, "citation_en": a.citation_en,
             "citation_ar": a.citation_ar, "appointed_at": a.appointed_at, "ended_at": a.ended_at,
             "endorsements_given": given.get(a.id, 0), **stats[s.id]} for a, s in rows]


def candidates(db: Session, area: str | None) -> list[dict[str, Any]]:
    """Active students who aren't ambassadors, most active first, to help the organisers choose."""
    stmt = (select(StudentProfile).join(User, User.id == StudentProfile.user_id)
            .where(User.status == "active",
                   ~select(Ambassador.id).where(Ambassador.student_id == StudentProfile.id,
                                                Ambassador.ended_at.is_(None)).exists()))
    if area:
        stmt = stmt.where(StudentProfile.home_area == area)
    rows = db.scalars(stmt).all()
    stats = _stats(db, [s.id for s in rows])

    def score(s: StudentProfile) -> float:
        st = stats[s.id]
        return (st["gigs_completed"] * 3 + st["stories_recorded"] * 3 + float(st["volunteer_hours"]) / 2
                + st["internships_completed"] * 4 + float(s.rating_avg))

    rows = sorted(rows, key=score, reverse=True)[:20]
    return [{"student_id": s.id, "full_name": s.full_name, "home_area": s.home_area,
             "is_minor": is_minor(s.date_of_birth), "rating_avg": s.rating_avg, **stats[s.id]} for s in rows]


def appoint(db: Session, actor: User, student_id: uuid.UUID, area: str, citation_en: str | None,
            citation_ar: str | None) -> Ambassador:
    s = db.scalars(select(StudentProfile).join(User, User.id == StudentProfile.user_id)
                   .where(StudentProfile.id == student_id, User.status == "active")).first()
    if s is None:
        raise not_found("student")
    a = db.scalar(select(Ambassador).where(Ambassador.student_id == s.id))
    if a is not None and a.ended_at is None:
        raise ApiError(409, "CONFLICT")
    if a is None:
        a = Ambassador(student_id=s.id, area=area, appointed_by=actor.id, appointed_at=now_utc(),
                       citation_en=citation_en, citation_ar=citation_ar)
        db.add(a)
    else:  # re-appointed
        a.area, a.citation_en, a.citation_ar = area, citation_en, citation_ar
        a.appointed_by, a.appointed_at, a.ended_at = actor.id, now_utc(), None
    db.flush()
    audit(db, actor.id, "ambassador.appointed", "student", s.id, {"area": area})
    notify_user(db, s.user_id, "ambassador.appointed", area=area)
    if is_minor(s.date_of_birth):
        notify_guardian(db, s, "guardian.ambassador_appointed", area=area)
    db.commit()
    return a


def end(db: Session, actor: User, ambassador_id: uuid.UUID) -> Ambassador:
    a = db.get(Ambassador, ambassador_id)
    if a is None:
        raise not_found("ambassador")
    if a.ended_at is not None:
        raise ApiError(409, "INVALID_TRANSITION", current="ended", target="ended")
    a.ended_at = now_utc()
    audit(db, actor.id, "ambassador.ended", "student", a.student_id, {"area": a.area})
    db.commit()
    return a


# ------------------------------------------------------------------ public

def public_youth(db: Session) -> dict[str, Any]:
    from app.services.internships import internship_out

    ambassadors = [{"first_name": first_name(r["full_name"]), "area": r["area"], "citation_en": r["citation_en"],
                    "citation_ar": r["citation_ar"], "since": r["appointed_at"].date(),
                    "stories_recorded": r["stories_recorded"], "volunteer_hours": r["volunteer_hours"],
                    "gigs_completed": r["gigs_completed"], "endorsements_given": r["endorsements_given"]}
                   for r in list_all(db)]
    rows = db.execute(
        select(Internship, BusinessProfile).join(BusinessProfile, BusinessProfile.id == Internship.business_id)
        .join(User, User.id == BusinessProfile.user_id)
        .where(Internship.status == "open", Internship.ends_on >= dubai_today(), User.status == "active")
        .order_by(Internship.starts_on)
    ).all()
    keep = ("id", "business_id", "business_name_en", "business_name_ar", "title_en", "title_ar", "description_en",
            "description_ar", "track", "area", "starts_on", "ends_on", "hours_per_week", "seats_left", "stipend_aed",
            "min_age", "funding_source")
    internships = [{k: v for k, v in internship_out(db, i, b).items() if k in keep} for i, b in rows]
    count = lambda status: db.scalar(select(func.count()).select_from(InternshipPlacement).where(  # noqa: E731
        InternshipPlacement.status == status)) or 0
    return {"ambassadors": ambassadors, "internships": internships,
            "totals": {"interns_now": count("active"), "internships_completed": count("completed"),
                       "ambassadors": len(ambassadors)}}
