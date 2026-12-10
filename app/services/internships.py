"""Internships: a business offers a placement, the organisers approve it and decide who funds the stipend,
students apply, interns log their hours, the business verifies them and completes the placement.

Completing a placement records the stipend as an earning (owed), paid through the normal Payments flow,
and gives the student a verification code that anyone can check at /verify/{code}.

Safeguarding: every internship names a supervisor, and the guardian of an under-18 intern is told when
they are accepted and when they finish."""

import secrets
import uuid
from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.errors import ApiError, not_found
from app.models import (
    Ambassador, BusinessProfile, Certificate, Earning, Endorsement, Internship, InternshipLog, InternshipPlacement,
    StudentProfile, User,
)
from app.services.attribution import REF_ALPHABET
from app.services.audit import audit
from app.services.common import dubai_today, is_minor, now_utc
from app.services.notifications import first_name, notify_guardian, notify_user

EDITABLE = ("draft", "rejected")
CODE_PREFIX = "RAWI-"


def age_on(dob: date, day: date) -> int:
    return day.year - dob.year - ((day.month, day.day) < (dob.month, dob.day))


def _student_user_id(db: Session, student_id: uuid.UUID) -> uuid.UUID | None:
    return db.scalar(select(StudentProfile.user_id).where(StudentProfile.id == student_id))


def _seats_taken(db: Session, internship_id: uuid.UUID) -> int:
    return db.scalar(select(func.count()).select_from(InternshipPlacement).where(
        InternshipPlacement.internship_id == internship_id,
        InternshipPlacement.status.in_(("active", "completed")))) or 0


def internship_out(db: Session, i: Internship, business: BusinessProfile | None = None) -> dict[str, Any]:
    b = business or db.get(BusinessProfile, i.business_id)
    taken = _seats_taken(db, i.id)
    return {
        "id": i.id, "business_id": i.business_id,
        "business_name_en": b.name_en if b else None, "business_name_ar": b.name_ar if b else None,
        "title_en": i.title_en, "title_ar": i.title_ar, "description_en": i.description_en,
        "description_ar": i.description_ar, "track": i.track, "area": i.area, "starts_on": i.starts_on,
        "ends_on": i.ends_on, "hours_per_week": i.hours_per_week, "seats": i.seats, "seats_left": max(0, i.seats - taken),
        "stipend_aed": i.stipend_aed, "min_age": i.min_age, "supervisor_name": i.supervisor_name,
        "funding_requested": i.funding_requested, "funding_source": i.funding_source, "status": i.status,
        "review_note": i.review_note, "created_at": i.created_at,
    }


# ------------------------------------------------------------------ business

def own(db: Session, business: BusinessProfile, internship_id: uuid.UUID) -> Internship:
    i = db.get(Internship, internship_id)
    if i is None or i.business_id != business.id:
        raise not_found("internship")
    return i


def _check_dates(starts_on: date, ends_on: date) -> None:
    if ends_on < starts_on:
        raise ApiError(422, "EVENT_DATES_INVALID")


def create(db: Session, business: BusinessProfile, data: dict[str, Any]) -> Internship:
    _check_dates(data["starts_on"], data["ends_on"])
    i = Internship(business_id=business.id, status="draft", **data)
    db.add(i)
    db.commit()
    return i


def update(db: Session, business: BusinessProfile, internship_id: uuid.UUID, data: dict[str, Any]) -> Internship:
    i = own(db, business, internship_id)
    if i.status not in EDITABLE:
        raise ApiError(409, "NOT_ALLOWED_IN_STATE", status=i.status)
    for k, v in data.items():
        setattr(i, k, v)
    _check_dates(i.starts_on, i.ends_on)
    if not (i.title_en or i.title_ar):
        raise ApiError(422, "VALIDATION_ERROR")
    db.commit()
    return i


def submit(db: Session, business: BusinessProfile, internship_id: uuid.UUID) -> Internship:
    i = own(db, business, internship_id)
    if i.status not in EDITABLE:
        raise ApiError(409, "INVALID_TRANSITION", current=i.status, target="pending")
    if i.ends_on < dubai_today():
        raise ApiError(422, "EVENT_DATES_INVALID")
    i.status, i.review_note = "pending", None
    db.commit()
    return i


def close(db: Session, business: BusinessProfile, internship_id: uuid.UUID) -> Internship:
    """Stop taking applications. Pending applications are rejected; active interns carry on."""
    i = own(db, business, internship_id)
    if i.status != "open":
        raise ApiError(409, "INVALID_TRANSITION", current=i.status, target="closed")
    i.status = "closed"
    for p in db.scalars(select(InternshipPlacement).where(InternshipPlacement.internship_id == i.id,
                                                         InternshipPlacement.status == "applied")):
        p.status = "rejected"
        uid = _student_user_id(db, p.student_id)
        if uid:
            notify_user(db, uid, "internship.closed", internship_id=str(i.id))
    db.commit()
    return i


def list_for_business(db: Session, business: BusinessProfile) -> list[dict[str, Any]]:
    rows = db.scalars(select(Internship).where(Internship.business_id == business.id)
                      .order_by(Internship.starts_on.desc())).all()
    counts = dict(db.execute(
        select(InternshipPlacement.internship_id, func.count())
        .join(Internship, Internship.id == InternshipPlacement.internship_id)
        .where(Internship.business_id == business.id, InternshipPlacement.status == "applied")
        .group_by(InternshipPlacement.internship_id)).all())
    return [{**internship_out(db, i, business), "applicants": counts.get(i.id, 0)} for i in rows]


def endorsements_for(db: Session, student_ids: list[uuid.UUID]) -> dict[uuid.UUID, list[dict]]:
    """Active ambassadors' endorsements of these students, for businesses choosing who to work with."""
    if not student_ids:
        return {}
    out: dict[uuid.UUID, list[dict]] = {}
    rows = db.execute(
        select(Endorsement, Ambassador.area, StudentProfile.full_name)
        .join(Ambassador, Ambassador.id == Endorsement.ambassador_id)
        .join(StudentProfile, StudentProfile.id == Ambassador.student_id)
        .where(Endorsement.student_id.in_(student_ids), Ambassador.ended_at.is_(None))
        .order_by(Endorsement.created_at)
    ).all()
    for e, area, name in rows:
        out.setdefault(e.student_id, []).append(
            {"ambassador_first_name": first_name(name), "area": area, "note": e.note, "at": e.created_at})
    return out


def _hours(db: Session, placement_id: uuid.UUID, status: str) -> Decimal:
    return db.scalar(select(func.coalesce(func.sum(InternshipLog.hours), 0)).where(
        InternshipLog.placement_id == placement_id, InternshipLog.status == status)) or Decimal("0")


def placement_view(db: Session, p: InternshipPlacement, student: StudentProfile, for_business: bool) -> dict:
    logs = db.scalars(select(InternshipLog).where(InternshipLog.placement_id == p.id)
                      .order_by(InternshipLog.work_date.desc(), InternshipLog.created_at.desc())).all()
    out = {
        "id": p.id, "internship_id": p.internship_id, "status": p.status, "message": p.message,
        "accepted_at": p.accepted_at, "completed_at": p.completed_at, "completion_note": p.completion_note,
        "verification_code": p.verification_code, "created_at": p.created_at,
        "hours_verified": _hours(db, p.id, "verified"), "hours_submitted": _hours(db, p.id, "submitted"),
        "logs": [{"id": lg.id, "work_date": lg.work_date, "hours": lg.hours, "summary": lg.summary,
                  "status": lg.status} for lg in logs],
    }
    if for_business:
        # Same privacy as everywhere else: no contact details, no date of birth.
        out["student"] = {"id": student.id, "full_name": student.full_name, "home_area": student.home_area,
                          "education_level": student.education_level, "institution_name": student.institution_name,
                          "skills": student.skills, "rating_avg": student.rating_avg,
                          "rating_count": student.rating_count, "is_minor": is_minor(student.date_of_birth)}
    return out


def placements_for_business(db: Session, business: BusinessProfile, internship_id: uuid.UUID) -> list[dict]:
    i = own(db, business, internship_id)
    rows = db.execute(
        select(InternshipPlacement, StudentProfile)
        .join(StudentProfile, StudentProfile.id == InternshipPlacement.student_id)
        .where(InternshipPlacement.internship_id == i.id)
        .order_by(InternshipPlacement.created_at)
    ).all()
    endorsed = endorsements_for(db, [s.id for _, s in rows])
    return [{**placement_view(db, p, s, True), "endorsements": endorsed.get(s.id, [])} for p, s in rows]


def _placement_for_business(db: Session, business: BusinessProfile, placement_id: uuid.UUID,
                            lock: bool = False) -> tuple[InternshipPlacement, Internship]:
    stmt = (select(InternshipPlacement, Internship).join(Internship, Internship.id == InternshipPlacement.internship_id)
            .where(InternshipPlacement.id == placement_id))
    if lock:
        stmt = stmt.with_for_update(of=Internship)
    row = db.execute(stmt).first()
    if row is None or row[1].business_id != business.id:
        raise not_found("placement")
    return row[0], row[1]


def decide_application(db: Session, actor: User, business: BusinessProfile, placement_id: uuid.UUID,
                       decision: str) -> InternshipPlacement:
    p, i = _placement_for_business(db, business, placement_id, lock=True)
    if p.status != "applied":
        raise ApiError(409, "INVALID_TRANSITION", current=p.status, target=decision)
    student = db.get(StudentProfile, p.student_id)
    uid = _student_user_id(db, p.student_id)
    if decision == "accept":
        if i.status != "open":
            raise ApiError(409, "INTERNSHIP_NOT_OPEN")
        if _seats_taken(db, i.id) >= i.seats:
            raise ApiError(409, "INTERNSHIP_FULL")
        if db.scalar(select(User.status).where(User.id == uid)) != "active":
            raise ApiError(409, "STUDENT_NOT_ACTIVE")
        p.status, p.accepted_at = "active", now_utc()
        if uid:
            notify_user(db, uid, "internship.accepted", internship_id=str(i.id))
        if student is not None and is_minor(student.date_of_birth):
            notify_guardian(db, student, "guardian.internship_accepted", internship=i.title_en or i.title_ar,
                            business=business.name_en or business.name_ar, supervisor=i.supervisor_name,
                            starts_on=i.starts_on.isoformat(), ends_on=i.ends_on.isoformat())
    else:
        p.status = "rejected"
        if uid:
            notify_user(db, uid, "internship.rejected", internship_id=str(i.id))
    db.commit()
    return p


def review_log(db: Session, actor: User, business: BusinessProfile, log_id: uuid.UUID, decision: str) -> InternshipLog:
    row = db.execute(
        select(InternshipLog, InternshipPlacement, Internship)
        .join(InternshipPlacement, InternshipPlacement.id == InternshipLog.placement_id)
        .join(Internship, Internship.id == InternshipPlacement.internship_id)
        .where(InternshipLog.id == log_id)
    ).first()
    if row is None or row[2].business_id != business.id:
        raise not_found("log")
    lg, p, _ = row
    if p.status != "active":
        raise ApiError(409, "NOT_ALLOWED_IN_STATE", status=p.status)
    lg.status = "verified" if decision == "verify" else "rejected"
    lg.reviewed_by, lg.reviewed_at = actor.id, now_utc()
    db.commit()
    return lg


def _new_code(db: Session) -> str:
    for _ in range(10):
        code = CODE_PREFIX + "".join(secrets.choice(REF_ALPHABET) for _ in range(10))
        taken = db.scalar(select(Certificate.id).where(Certificate.verification_code == code)) or db.scalar(
            select(InternshipPlacement.id).where(InternshipPlacement.verification_code == code))
        if not taken:
            return code
    raise ApiError(409, "CONFLICT")  # pragma: no cover


def complete(db: Session, actor: User, business: BusinessProfile, placement_id: uuid.UUID,
             note: str | None) -> InternshipPlacement:
    """Finish a placement: snapshot the verified hours, record the stipend as owed, issue the code."""
    p, i = _placement_for_business(db, business, placement_id, lock=True)
    if p.status != "active":
        raise ApiError(409, "INVALID_TRANSITION", current=p.status, target="completed")
    hours = _hours(db, p.id, "verified")
    if hours <= 0:
        raise ApiError(409, "NOTHING_TO_CERTIFY")
    p.status, p.completed_at, p.completion_note = "completed", now_utc(), note
    p.verified_hours = Decimal(hours).quantize(Decimal("0.1"))
    p.verification_code = _new_code(db)
    for lg in db.scalars(select(InternshipLog).where(InternshipLog.placement_id == p.id,
                                                    InternshipLog.status == "submitted")):
        lg.status = "rejected"  # unreviewed entries are not part of the record
    if i.stipend_aed > 0:
        db.add(Earning(student_id=p.student_id, placement_id=p.id, type="stipend", amount_aed=i.stipend_aed,
                       status="owed", funding_source=i.funding_source or i.funding_requested,
                       note=f"Internship stipend: {i.title_en or i.title_ar}"))
    audit(db, actor.id, "internship.completed", "internship_placement", p.id,
          {"hours": p.verified_hours, "stipend_aed": i.stipend_aed, "funding_source": i.funding_source})
    uid = _student_user_id(db, p.student_id)
    if uid:
        notify_user(db, uid, "internship.completed", code=p.verification_code)
    student = db.get(StudentProfile, p.student_id)
    if student is not None and is_minor(student.date_of_birth):
        notify_guardian(db, student, "guardian.internship_completed", internship=i.title_en or i.title_ar)
    db.commit()
    return p


# ------------------------------------------------------------------ organiser

def list_for_organiser(db: Session, status: str | None) -> list[dict[str, Any]]:
    stmt = select(Internship, BusinessProfile).join(BusinessProfile, BusinessProfile.id == Internship.business_id)
    if status:
        stmt = stmt.where(Internship.status == status)
    return [internship_out(db, i, b) for i, b in db.execute(stmt.order_by(Internship.created_at.desc())).all()]


def decide(db: Session, actor: User, internship_id: uuid.UUID, decision: str, funding_source: str | None,
           note: str | None) -> Internship:
    i = db.get(Internship, internship_id)
    if i is None:
        raise not_found("internship")
    if i.status != "pending":
        raise ApiError(409, "INVALID_TRANSITION", current=i.status, target=decision)
    owner = db.scalar(select(BusinessProfile.user_id).where(BusinessProfile.id == i.business_id))
    if decision == "approve":
        i.status, i.funding_source = "open", funding_source or i.funding_requested
    else:
        if not note:
            raise ApiError(422, "NOTE_REQUIRED")
        i.status = "rejected"
    i.reviewed_by, i.review_note = actor.id, note
    audit(db, actor.id, f"internship.{'approved' if decision == 'approve' else 'rejected'}", "internship", i.id,
          {"funding_source": i.funding_source, "note": note})
    if owner:
        notify_user(db, owner, f"internship.{'approved' if decision == 'approve' else 'rejected'}",
                    internship_id=str(i.id))
    db.commit()
    return i


# ------------------------------------------------------------------ students

def board(db: Session, student: StudentProfile, track: str | None, area: str | None) -> list[dict[str, Any]]:
    today = dubai_today()
    stmt = (select(Internship, BusinessProfile).join(BusinessProfile, BusinessProfile.id == Internship.business_id)
            .join(User, User.id == BusinessProfile.user_id)
            .where(Internship.status == "open", Internship.ends_on >= today, User.status == "active"))
    if track:
        stmt = stmt.where(Internship.track == track)
    if area:
        stmt = stmt.where(Internship.area == area)
    mine = dict(db.execute(select(InternshipPlacement.internship_id, InternshipPlacement.status)
                           .where(InternshipPlacement.student_id == student.id)).all())
    age = age_on(student.date_of_birth, today)
    out = []
    for i, b in db.execute(stmt.order_by(Internship.starts_on)).all():
        item = internship_out(db, i, b)
        item["my_status"] = mine.get(i.id)
        item["eligible"] = i.min_age is None or age >= i.min_age
        out.append(item)
    return out


def apply(db: Session, student: StudentProfile, internship_id: uuid.UUID, message: str | None) -> InternshipPlacement:
    i = db.get(Internship, internship_id)
    if i is None or i.status != "open" or i.ends_on < dubai_today():
        raise ApiError(409, "INTERNSHIP_NOT_OPEN")
    if i.min_age is not None and age_on(student.date_of_birth, dubai_today()) < i.min_age:
        raise ApiError(409, "TOO_YOUNG")
    if db.scalar(select(InternshipPlacement.id).where(InternshipPlacement.internship_id == i.id,
                                                      InternshipPlacement.student_id == student.id)):
        raise ApiError(409, "ALREADY_APPLIED")
    p = InternshipPlacement(internship_id=i.id, student_id=student.id, message=message, status="applied")
    db.add(p)
    owner = db.scalar(select(BusinessProfile.user_id).where(BusinessProfile.id == i.business_id))
    if owner:
        notify_user(db, owner, "internship.application", internship_id=str(i.id))
    db.commit()
    return p


def _own_placement(db: Session, student: StudentProfile, placement_id: uuid.UUID) -> InternshipPlacement:
    p = db.get(InternshipPlacement, placement_id)
    if p is None or p.student_id != student.id:
        raise not_found("placement")
    return p


def withdraw(db: Session, student: StudentProfile, placement_id: uuid.UUID) -> InternshipPlacement:
    p = _own_placement(db, student, placement_id)
    if p.status != "applied":
        raise ApiError(409, "INVALID_TRANSITION", current=p.status, target="withdrawn")
    p.status = "withdrawn"
    db.commit()
    return p


def my_placements(db: Session, student: StudentProfile) -> list[dict[str, Any]]:
    rows = db.execute(
        select(InternshipPlacement, Internship, BusinessProfile)
        .join(Internship, Internship.id == InternshipPlacement.internship_id)
        .join(BusinessProfile, BusinessProfile.id == Internship.business_id)
        .where(InternshipPlacement.student_id == student.id)
        .order_by(InternshipPlacement.created_at.desc())
    ).all()
    return [{**placement_view(db, p, student, False), "internship": internship_out(db, i, b)} for p, i, b in rows]


def log_hours(db: Session, student: StudentProfile, placement_id: uuid.UUID, work_date: date, hours: Decimal,
              summary: str) -> InternshipLog:
    p = _own_placement(db, student, placement_id)
    if p.status != "active":
        raise ApiError(409, "NOT_ALLOWED_IN_STATE", status=p.status)
    i = db.get(Internship, p.internship_id)
    assert i is not None
    if work_date > dubai_today() or work_date < i.starts_on or work_date > i.ends_on:
        raise ApiError(422, "LOG_DATE_OUTSIDE_INTERNSHIP")
    lg = InternshipLog(placement_id=p.id, work_date=work_date, hours=hours, summary=summary.strip())
    db.add(lg)
    db.commit()
    return lg


def verify(db: Session, code: str) -> dict[str, Any] | None:
    """Public check of a completed internship (same /verify page as volunteering certificates)."""
    row = db.execute(
        select(InternshipPlacement, Internship, BusinessProfile, StudentProfile)
        .join(Internship, Internship.id == InternshipPlacement.internship_id)
        .join(BusinessProfile, BusinessProfile.id == Internship.business_id)
        .join(StudentProfile, StudentProfile.id == InternshipPlacement.student_id)
        .where(InternshipPlacement.verification_code == code, InternshipPlacement.status == "completed")
    ).first()
    if row is None:
        return None
    p, i, b, s = row
    return {
        "valid": True, "kind": "internship", "verification_code": p.verification_code, "full_name": s.full_name,
        "total_hours": p.verified_hours or Decimal("0"), "issued_at": p.completed_at, "events": [],
        "internship": {"title_en": i.title_en, "title_ar": i.title_ar, "track": i.track, "area": i.area,
                       "host_name_en": b.name_en, "host_name_ar": b.name_ar, "supervisor_name": i.supervisor_name,
                       "starts_on": i.starts_on, "ends_on": i.ends_on, "completion_note": p.completion_note},
    }
