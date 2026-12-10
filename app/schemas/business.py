import re
import uuid
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Any, Literal

from pydantic import AfterValidator, AwareDatetime, BaseModel, Field, field_validator, model_validator

from app.models.enums import AREAS, BUSINESS_CATEGORIES, EVENT_TYPES, INTERESTS, PLATFORMS, SKILLS
from app.schemas.common import (
    HttpsUrl, In, InstagramUrl, Lat, Lng, Money, Out, Percent, Phone, SnapchatUrl, TiktokUrl, UploadUrl, require_pair,
)
from app.schemas.views import StudentForBusiness

WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
_HHMM = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


def _opening_hours(v: Any) -> Any:
    if v is None or v == "by_appointment":
        return v
    if not isinstance(v, dict) or not v:
        raise ValueError('opening_hours must be "by_appointment" or {weekday: [{open, close}]}')
    clean: dict[str, list[dict[str, str]]] = {}
    for day, slots in v.items():
        if day not in WEEKDAYS:
            raise ValueError(f"unknown weekday {day!r} (use {', '.join(WEEKDAYS)})")
        if not isinstance(slots, list) or len(slots) > 4:
            raise ValueError("each weekday needs a list of at most 4 {open, close} slots")
        out = []
        for slot in slots:
            if not isinstance(slot, dict) or set(slot) != {"open", "close"}:
                raise ValueError("each slot is {open: 'HH:MM', close: 'HH:MM'}")
            o, c = slot["open"], slot["close"]
            if not (isinstance(o, str) and isinstance(c, str) and _HHMM.match(o) and _HHMM.match(c)) or o >= c:
                raise ValueError("slot times must be HH:MM with open before close")
            out.append({"open": o, "close": c})
        clean[day] = out
    return clean


OpeningHours = Annotated[Any, AfterValidator(_opening_hours)]
Area = Literal[AREAS]  # type: ignore[valid-type]
Platform = Literal[PLATFORMS]  # type: ignore[valid-type]
Skill = Literal[SKILLS]  # type: ignore[valid-type]


class ProfileIn(In):
    """Full replace of the editable profile fields (PUT)."""

    name_en: str | None = Field(default=None, max_length=200)
    name_ar: str | None = Field(default=None, max_length=200)
    category: Literal[BUSINESS_CATEGORIES]  # type: ignore[valid-type]
    story_en: str | None = Field(default=None, max_length=5000)
    story_ar: str | None = Field(default=None, max_length=5000)
    area: Area | None = None
    address_text: str | None = Field(default=None, max_length=500)
    lat: Lat | None = None
    lng: Lng | None = None
    opening_hours: OpeningHours = None
    welcomes_visitors: bool = False
    whatsapp_number: Phone = None
    instagram_url: InstagramUrl = None
    tiktok_url: TiktokUrl = None
    snapchat_url: SnapchatUrl = None
    logo_url: UploadUrl = None
    cover_url: UploadUrl = None

    @model_validator(mode="after")
    def _checks(self):
        require_pair(self, "name")
        if (self.lat is None) != (self.lng is None):
            raise ValueError("lat and lng go together")
        return self


class ProductIn(In):
    name_en: str | None = Field(default=None, max_length=200)
    name_ar: str | None = Field(default=None, max_length=200)
    description_en: str | None = Field(default=None, max_length=2000)
    description_ar: str | None = Field(default=None, max_length=2000)
    price_aed: Money
    unit: str | None = Field(default=None, max_length=50)
    image_url: UploadUrl = None
    is_available: bool = True
    sort_order: int | None = Field(default=None, ge=0, le=10_000)

    @model_validator(mode="after")
    def _pair(self):
        require_pair(self, "name")
        return self


class ProductPatch(In):
    name_en: str | None = Field(default=None, max_length=200)
    name_ar: str | None = Field(default=None, max_length=200)
    description_en: str | None = Field(default=None, max_length=2000)
    description_ar: str | None = Field(default=None, max_length=2000)
    price_aed: Money | None = None
    unit: str | None = Field(default=None, max_length=50)
    image_url: UploadUrl = None
    is_available: bool | None = None
    sort_order: int | None = Field(default=None, ge=0, le=10_000)


class ProductOut(Out):
    id: uuid.UUID
    business_id: uuid.UUID
    name_en: str | None
    name_ar: str | None
    description_en: str | None
    description_ar: str | None
    price_aed: Decimal
    unit: str | None
    image_url: str | None
    is_available: bool
    sort_order: int


class ReorderIn(In):
    ids: list[uuid.UUID] = Field(min_length=1, max_length=500)


class OrderOut(Out):
    id: uuid.UUID
    reference: str
    customer_name: str
    customer_phone: str
    items: list[dict[str, Any]]
    total_aed: Decimal
    channel: str
    status: str
    creator_code_id: uuid.UUID | None
    confirmed_at: datetime | None
    created_at: datetime


class OrderStatusIn(In):
    status: Literal["confirmed", "fulfilled", "cancelled"]


class StallIn(In):
    stall_label: str = Field(min_length=1, max_length=50)


class StallOut(Out):
    """Never includes qr_secret."""

    id: uuid.UUID
    business_id: uuid.UUID
    festival_edition_id: uuid.UUID
    stall_label: str
    is_active: bool
    created_at: datetime


class QrOut(BaseModel):
    token: str
    scan_url: str
    expires_in: int
    png_data_url: str


class DeliverableSpec(In):
    type: Literal["reel", "post", "story", "video", "photo_set", "article", "other"]
    count: int = Field(ge=1, le=20)
    platform: Platform


class GigIn(In):
    title_en: str | None = Field(default=None, max_length=200)
    title_ar: str | None = Field(default=None, max_length=200)
    brief_en: str | None = Field(default=None, max_length=5000)
    brief_ar: str | None = Field(default=None, max_length=5000)
    deliverables: list[DeliverableSpec] = Field(min_length=1, max_length=10)
    skills_needed: list[Skill] = Field(default_factory=list, max_length=len(SKILLS))
    fee_aed: Money = Decimal(0)
    commission_percent: Percent = Decimal(0)
    deadline: AwareDatetime | None = None
    requires_story_session: bool = True

    @model_validator(mode="after")
    def _pairs(self):
        require_pair(self, "title")
        require_pair(self, "brief")
        return self


class GigPatch(In):
    title_en: str | None = Field(default=None, max_length=200)
    title_ar: str | None = Field(default=None, max_length=200)
    brief_en: str | None = Field(default=None, max_length=5000)
    brief_ar: str | None = Field(default=None, max_length=5000)
    deliverables: list[DeliverableSpec] | None = Field(default=None, min_length=1, max_length=10)
    skills_needed: list[Skill] | None = None
    fee_aed: Money | None = None
    commission_percent: Percent | None = None
    deadline: AwareDatetime | None = None
    requires_story_session: bool | None = None


class GigOut(Out):
    id: uuid.UUID
    business_id: uuid.UUID
    title_en: str | None
    title_ar: str | None
    brief_en: str | None
    brief_ar: str | None
    deliverables: list[dict[str, Any]]
    skills_needed: list[str]
    fee_aed: Decimal
    commission_percent: Decimal
    deadline: datetime | None
    status: str
    requires_story_session: bool
    created_at: datetime


class InviteIn(In):
    student_id: uuid.UUID
    message: str | None = Field(default=None, max_length=2000)


class ApplicationDecisionIn(In):
    status: Literal["accepted", "rejected"]


class ApplicationForBusiness(Out):
    id: uuid.UUID
    gig_id: uuid.UUID
    initiated_by: str
    message: str | None
    status: str
    created_at: datetime
    student: StudentForBusiness


class SessionOut(Out):
    id: uuid.UUID
    collaboration_id: uuid.UUID
    scheduled_at: datetime
    location_text: str
    is_public_location: bool
    supervisor_name: str | None
    status: str
    notes_en: str | None
    notes_ar: str | None
    heritage_topics: list[str]
    student_submitted_at: datetime | None
    business_confirmed_at: datetime | None
    shared_publicly: bool
    hidden_by_business_at: datetime | None


class DeliverableOut(Out):
    id: uuid.UUID
    collaboration_id: uuid.UUID
    platform: str
    post_url: str
    caption: str | None
    status: str
    feedback: str | None
    created_at: datetime


class SessionActionIn(In):
    # hide_story / show_story: keep a completed session's notes off (or back on) the public pages.
    action: Literal["confirm", "cancel", "hide_story", "show_story"]


class DeliverableReviewIn(In):
    status: Literal["approved", "changes_requested"]
    feedback: str | None = Field(default=None, max_length=2000)

    @model_validator(mode="after")
    def _feedback(self):
        if self.status == "changes_requested" and not self.feedback:
            raise ValueError("feedback is required when requesting changes")
        return self


class RatingIn(In):
    stars: int = Field(ge=1, le=5)
    comment: str | None = Field(default=None, max_length=1000)


class _EventFields(In):
    title_en: str | None = Field(default=None, max_length=200)
    title_ar: str | None = Field(default=None, max_length=200)
    description_en: str | None = Field(default=None, max_length=5000)
    description_ar: str | None = Field(default=None, max_length=5000)
    accessibility_notes_en: str | None = Field(default=None, max_length=2000)
    accessibility_notes_ar: str | None = Field(default=None, max_length=2000)

    @field_validator("*", mode="before")
    @classmethod
    def _blank_to_none(cls, v: Any) -> Any:
        return None if v == "" else v


class EventIn(_EventFields):
    type: Literal[EVENT_TYPES]  # type: ignore[valid-type]
    interests: list[Literal[INTERESTS]] = Field(default_factory=list, max_length=len(INTERESTS))  # type: ignore[valid-type]
    area: Area
    location_text: str = Field(min_length=2, max_length=500)
    lat: Lat
    lng: Lng
    starts_at: AwareDatetime
    ends_at: AwareDatetime
    duration_minutes: int = Field(ge=1, le=60 * 24 * 14)
    capacity: int = Field(ge=1, le=100_000)
    base_price_aed: Money = Decimal(0)
    family_friendly: bool = False
    min_age: int | None = Field(default=None, ge=0, le=99)
    min_tier_id: uuid.UUID | None = None
    gives_stamp: bool = True
    volunteer_slots: int = Field(default=0, ge=0, le=500)

    @model_validator(mode="after")
    def _checks(self):
        require_pair(self, "title")
        require_pair(self, "description")
        if self.ends_at <= self.starts_at:
            raise ValueError("ends_at must be after starts_at")
        return self


class EventPatch(_EventFields):
    """Field edits, or a status change to cancelled / completed (not both)."""

    type: Literal[EVENT_TYPES] | None = None  # type: ignore[valid-type]
    interests: list[Literal[INTERESTS]] | None = None  # type: ignore[valid-type]
    area: Area | None = None
    location_text: str | None = Field(default=None, min_length=2, max_length=500)
    lat: Lat | None = None
    lng: Lng | None = None
    starts_at: AwareDatetime | None = None
    ends_at: AwareDatetime | None = None
    duration_minutes: int | None = Field(default=None, ge=1, le=60 * 24 * 14)
    capacity: int | None = Field(default=None, ge=1, le=100_000)
    base_price_aed: Money | None = None
    family_friendly: bool | None = None
    min_age: int | None = Field(default=None, ge=0, le=99)
    min_tier_id: uuid.UUID | None = None
    gives_stamp: bool | None = None
    volunteer_slots: int | None = Field(default=None, ge=0, le=500)
    status: Literal["cancelled", "completed"] | None = None


class CheckinIn(In):
    ticket_code: str = Field(min_length=3, max_length=32)


class VolunteerReviewIn(In):
    status: Literal["approved", "rejected", "attended", "no_show"]
    hours: Decimal | None = Field(default=None, gt=0, le=24, max_digits=4, decimal_places=1)


class VolunteerForBusiness(Out):
    id: uuid.UUID
    event_id: uuid.UUID
    role_text: str | None
    status: str
    hours: Decimal | None
    verified_at: datetime | None
    student: StudentForBusiness


class MarkPaidIn(In):
    ids: list[uuid.UUID] = Field(min_length=1, max_length=500)
    funding_source: Literal["business", "committee", "other"] = "business"
    note: str | None = Field(default=None, max_length=1000)


__all__ = ["HttpsUrl"]
