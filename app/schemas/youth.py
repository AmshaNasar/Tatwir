import uuid
from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import Field, model_validator

from app.models.enums import AREAS, FUNDING_SOURCES, INTERNSHIP_TRACKS
from app.schemas.common import In, Money

Track = Literal[INTERNSHIP_TRACKS]  # type: ignore[valid-type]
AreaT = Literal[AREAS]  # type: ignore[valid-type]
Funding = Literal[FUNDING_SOURCES]  # type: ignore[valid-type]


class InternshipIn(In):
    title_en: str | None = Field(default=None, max_length=200)
    title_ar: str | None = Field(default=None, max_length=200)
    description_en: str | None = Field(default=None, max_length=4000)
    description_ar: str | None = Field(default=None, max_length=4000)
    track: Track
    area: AreaT
    starts_on: date
    ends_on: date
    hours_per_week: int = Field(ge=1, le=40)
    seats: int = Field(default=1, ge=1, le=50)
    stipend_aed: Money = Decimal("0")
    min_age: int | None = Field(default=None, ge=13, le=30)
    supervisor_name: str = Field(min_length=2, max_length=200)
    funding_requested: Funding = "committee"

    @model_validator(mode="after")
    def _title(self):
        if not (self.title_en or self.title_ar):
            raise ValueError("title_en or title_ar is required")
        return self


class InternshipPatch(In):
    title_en: str | None = Field(default=None, max_length=200)
    title_ar: str | None = Field(default=None, max_length=200)
    description_en: str | None = Field(default=None, max_length=4000)
    description_ar: str | None = Field(default=None, max_length=4000)
    track: Track | None = None
    area: AreaT | None = None
    starts_on: date | None = None
    ends_on: date | None = None
    hours_per_week: int | None = Field(default=None, ge=1, le=40)
    seats: int | None = Field(default=None, ge=1, le=50)
    stipend_aed: Money | None = None
    min_age: int | None = Field(default=None, ge=13, le=30)
    supervisor_name: str | None = Field(default=None, min_length=2, max_length=200)
    funding_requested: Funding | None = None


class ApplicationDecisionIn(In):
    decision: Literal["accept", "reject"]


class LogReviewIn(In):
    decision: Literal["verify", "reject"]


class CompleteIn(In):
    note: str | None = Field(default=None, max_length=1000)


class InternshipDecisionIn(In):
    decision: Literal["approve", "reject"]
    funding_source: Funding | None = None
    note: str | None = Field(default=None, max_length=1000)


class ApplyIn(In):
    message: str | None = Field(default=None, max_length=1000)


class LogIn(In):
    work_date: date
    hours: Decimal = Field(gt=0, le=12, max_digits=4, decimal_places=1)
    summary: str = Field(min_length=5, max_length=1000)


class AppointIn(In):
    student_id: uuid.UUID
    area: AreaT
    citation_en: str | None = Field(default=None, max_length=500)
    citation_ar: str | None = Field(default=None, max_length=500)


class EndorseIn(In):
    note: str = Field(min_length=5, max_length=500)

