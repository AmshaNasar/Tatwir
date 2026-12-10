"""Response models per audience (brief §6 rule 4, §15).

Businesses never see a student's phone, email, date of birth, enrolment document or
guardian details: StudentForBusiness simply has no such fields. qr_secret and hashes
appear in no schema at all."""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict

from app.models import BusinessProfile, Event, GuardianConsent, StudentProfile, User
from app.services.common import is_minor


class _Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# ------------------------------------------------------------------ businesses

class BusinessPublic(_Out):
    id: uuid.UUID
    name_en: str | None
    name_ar: str | None
    category: str
    story_en: str | None
    story_ar: str | None
    area: str | None
    address_text: str | None
    lat: Decimal | None
    lng: Decimal | None
    opening_hours: Any | None
    welcomes_visitors: bool
    whatsapp_number: str | None
    instagram_url: str | None
    tiktok_url: str | None
    snapchat_url: str | None
    logo_url: str | None
    cover_url: str | None
    rating_avg: Decimal
    rating_count: int


class BusinessSelf(BusinessPublic):
    user_id: uuid.UUID
    status: str
    status_note: str | None
    approved_at: datetime | None
    created_at: datetime


class BusinessForOrganiser(BusinessSelf):
    email: str
    phone: str | None
    approved_by: uuid.UUID | None


def business_self(p: BusinessProfile, u: User) -> BusinessSelf:
    return BusinessSelf.model_validate({**_cols(p), "status": u.status, "status_note": u.status_note})


def business_for_organiser(p: BusinessProfile, u: User) -> BusinessForOrganiser:
    return BusinessForOrganiser.model_validate(
        {**_cols(p), "status": u.status, "status_note": u.status_note, "email": u.email, "phone": u.phone}
    )


# ------------------------------------------------------------------ students

class StudentForBusiness(_Out):
    id: uuid.UUID
    full_name: str
    education_level: str
    institution_name: str | None
    grade_or_year: str | None
    home_area: str | None
    bio_en: str | None
    bio_ar: str | None
    skills: list[str]
    platforms: list[str]
    languages: list[str]
    avatar_url: str | None
    rating_avg: Decimal
    rating_count: int
    is_minor: bool  # needed for the safe-meeting rules; the date of birth itself is never shown
    endorsements: list[dict] = []  # from Youth Ambassadors (filled in where businesses browse students)


class StudentSelf(StudentForBusiness):
    user_id: uuid.UUID
    date_of_birth: date
    proof_of_enrolment_url: str | None
    status: str
    status_note: str | None
    consent_status: str | None
    approved_at: datetime | None
    created_at: datetime


class ConsentForOrganiser(_Out):
    id: uuid.UUID
    guardian_name: str
    guardian_phone: str | None
    guardian_email: str | None
    relationship: str
    status: str
    decided_at: datetime | None
    created_at: datetime


class StudentForOrganiser(StudentSelf):
    email: str
    phone: str | None
    consent: ConsentForOrganiser | None
    can_approve: bool


def student_for_business(p: StudentProfile) -> StudentForBusiness:
    return StudentForBusiness.model_validate({**_cols(p), "is_minor": is_minor(p.date_of_birth)})


def student_self(p: StudentProfile, u: User, consent_status: str | None) -> StudentSelf:
    return StudentSelf.model_validate({**_cols(p), "is_minor": is_minor(p.date_of_birth), "status": u.status,
                                       "status_note": u.status_note, "consent_status": consent_status})


def student_for_organiser(p: StudentProfile, u: User, consent: GuardianConsent | None) -> StudentForOrganiser:
    minor = is_minor(p.date_of_birth)
    consent_status = (consent.status if consent else "none") if minor else None
    can_approve = u.status == "pending" and (not minor or consent_status == "approved")
    return StudentForOrganiser.model_validate({
        **_cols(p), "is_minor": minor, "status": u.status, "status_note": u.status_note,
        "consent_status": consent_status, "email": u.email, "phone": u.phone,
        "consent": ConsentForOrganiser.model_validate(consent) if consent else None, "can_approve": can_approve,
    })


# ------------------------------------------------------------------ events

class EventOut(_Out):
    id: uuid.UUID
    host_business_id: uuid.UUID
    title_en: str | None
    title_ar: str | None
    description_en: str | None
    description_ar: str | None
    type: str
    interests: list[str]
    area: str
    location_text: str
    lat: Decimal
    lng: Decimal
    starts_at: datetime
    ends_at: datetime
    duration_minutes: int
    capacity: int
    base_price_aed: Decimal
    family_friendly: bool
    min_age: int | None
    accessibility_notes_en: str | None
    accessibility_notes_ar: str | None
    min_tier_id: uuid.UUID | None
    gives_stamp: bool
    volunteer_slots: int
    status: str
    rejection_note: str | None
    created_at: datetime


class EventPublic(_Out):
    """Published events for the public (no internal status notes)."""

    id: uuid.UUID
    host_business_id: uuid.UUID
    host_name_en: str | None = None
    host_name_ar: str | None = None
    title_en: str | None
    title_ar: str | None
    description_en: str | None
    description_ar: str | None
    type: str
    interests: list[str]
    area: str
    location_text: str
    lat: Decimal
    lng: Decimal
    starts_at: datetime
    ends_at: datetime
    duration_minutes: int
    capacity: int
    base_price_aed: Decimal
    family_friendly: bool
    min_age: int | None
    accessibility_notes_en: str | None
    accessibility_notes_ar: str | None
    gives_stamp: bool


def event_out(e: Event) -> EventOut:
    return EventOut.model_validate(e)


def _cols(obj: Any) -> dict[str, Any]:
    return {c.key: getattr(obj, c.key) for c in obj.__table__.columns}
