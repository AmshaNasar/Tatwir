import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Any, Literal

from pydantic import AwareDatetime, EmailStr, Field, StringConstraints, field_validator, model_validator

from app.models.enums import AREAS, EDUCATION_LEVELS, HERITAGE_TOPICS, PLATFORMS, SKILLS
from app.schemas.common import In, Out, Phone, RequiredHttpsUrl, UploadUrl

Platform = Literal[PLATFORMS]  # type: ignore[valid-type]
Skill = Literal[SKILLS]  # type: ignore[valid-type]
Topic = Literal[HERITAGE_TOPICS]  # type: ignore[valid-type]
Language = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=30)]


def _dedupe(v: list[Any] | None) -> list[Any] | None:
    return list(dict.fromkeys(v)) if v is not None else v


class StudentProfileIn(In):
    """Full replace of the editable profile (PUT). date_of_birth is fixed at sign-up."""

    full_name: str = Field(min_length=2, max_length=200)
    education_level: Literal[EDUCATION_LEVELS]  # type: ignore[valid-type]
    institution_name: str | None = Field(default=None, max_length=200)
    grade_or_year: str | None = Field(default=None, max_length=50)
    home_area: Literal[AREAS] | None = None  # type: ignore[valid-type]
    bio_en: str | None = Field(default=None, max_length=2000)
    bio_ar: str | None = Field(default=None, max_length=2000)
    skills: list[Skill] = Field(default_factory=list, max_length=len(SKILLS))
    platforms: list[Platform] = Field(default_factory=list, max_length=len(PLATFORMS))
    languages: list[Language] = Field(default_factory=list, max_length=10)
    avatar_url: UploadUrl = None
    # A private upload (kind=private_doc), referenced as /api/v1/files/{upload_id}.
    proof_of_enrolment_url: str | None = Field(default=None, max_length=200)

    dedupe_lists = field_validator("skills", "platforms", "languages")(_dedupe)

    @field_validator("proof_of_enrolment_url")
    @classmethod
    def _proof(cls, v: str | None) -> str | None:
        if v in (None, ""):
            return None
        if not v.startswith("/api/v1/files/"):
            raise ValueError("must be a private upload URL (/api/v1/files/{id})")
        return v


class GuardianIn(In):
    guardian_name: str = Field(min_length=2, max_length=200)
    relationship: str = Field(min_length=2, max_length=50)
    guardian_phone: Phone = None
    guardian_email: EmailStr | None = None

    @model_validator(mode="after")
    def _contact(self):
        if not self.guardian_phone and not self.guardian_email:
            raise ValueError("give the guardian's phone or email")
        if self.guardian_email:
            self.guardian_email = self.guardian_email.lower()
        return self


class GuardianOut(Out):
    consent_required: bool
    status: str | None  # none | pending | approved | declined | revoked; null for adults
    guardian_name: str | None = None
    relationship: str | None = None
    guardian_phone: str | None = None
    guardian_email: str | None = None
    link_expires_at: datetime | None = None
    decided_at: datetime | None = None
    requested_at: datetime | None = None


class PortfolioIn(In):
    title: str = Field(min_length=1, max_length=200)
    url: RequiredHttpsUrl
    platform: Platform | None = None
    thumbnail_url: UploadUrl = None


class PortfolioPatch(In):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    url: RequiredHttpsUrl | None = None
    platform: Platform | None = None
    thumbnail_url: UploadUrl = None


class PortfolioOut(Out):
    id: uuid.UUID
    title: str
    url: str
    platform: str | None
    thumbnail_url: str | None
    collaboration_id: uuid.UUID | None
    created_at: datetime


class ApplyIn(In):
    message: str | None = Field(default=None, max_length=1000)


class ApplicationActionIn(In):
    action: Literal["withdraw", "accept", "decline"]


class SessionIn(In):
    scheduled_at: AwareDatetime
    location_text: str = Field(min_length=2, max_length=500)
    is_public_location: bool = False
    supervisor_name: str | None = Field(default=None, max_length=200)


class SessionUpdateIn(In):
    """Submit what you learned (completes the session once the business also confirms), or cancel."""

    action: Literal["submit", "cancel"] = "submit"
    notes_en: str | None = Field(default=None, max_length=5000)
    notes_ar: str | None = Field(default=None, max_length=5000)
    heritage_topics: list[Topic] = Field(default_factory=list, max_length=len(HERITAGE_TOPICS))
    # Show these notes in Stories of Al Dhafra (first name only, contact details removed).
    share_publicly: bool = False

    dedupe_lists = field_validator("heritage_topics")(_dedupe)


class DeliverableItemIn(In):
    platform: Platform
    post_url: RequiredHttpsUrl
    caption: str | None = Field(default=None, max_length=2200)


class DeliverablesIn(In):
    items: list[DeliverableItemIn] = Field(min_length=1, max_length=20)


class SignupIn(In):
    role_text: str | None = Field(default=None, max_length=200)


class CertificateOut(Out):
    id: uuid.UUID
    total_hours: Decimal
    issued_at: datetime
    verification_code: str
    verify_url: str
    pdf_url: str


class BadgeOut(Out):
    kind: str
    awarded_at: datetime


class ConsentDecisionIn(In):
    decision: Literal["approve", "decline"]


class ConsentView(Out):
    student_first_name: str
    institution_name: str | None
    guardian_name: str
    relationship: str
    status: str
    expires_at: datetime | None


class VerifyEvent(Out):
    title_en: str | None
    title_ar: str | None
    host_name_en: str | None
    host_name_ar: str | None
    date: date
    hours: Decimal


class VerifyOut(Out):
    valid: bool
    kind: str = "volunteering"  # or "internship"
    verification_code: str
    full_name: str
    total_hours: Decimal
    issued_at: datetime
    events: list[VerifyEvent]
    internship: dict | None = None
