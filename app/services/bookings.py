"""Visitors' side of year-round events: the calendar at their own price, booking, tickets, cancelling.

The price depends on the visitor's stamp level (concept §06): stamps are never spent, the total decides the
level, and the level's discount applies to every ticket. Some events are kept for higher levels
(`min_tier_id`, e.g. early booking for Friend of Liwa). The host checks the ticket code on arrival
(services/events.check_in), which counts as a return visit and adds a stamp."""

import secrets
import uuid
from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.errors import ApiError, not_found
from app.models import Booking, BusinessProfile, Event, PassportHolder, StampTier, User
from app.services import visitors
from app.services.attribution import REF_ALPHABET
from app.services.common import dubai_day_after, dubai_day_start, money, now_utc

ACTIVE = ("booked", "checked_in")
MAX_PARTY = 10


def price_for(base: Decimal, discount: Decimal) -> Decimal:
    return money(base * (100 - discount) / 100)


def seats_taken(db: Session, event_ids: list[uuid.UUID]) -> dict[uuid.UUID, int]:
    if not event_ids:
        return {}
    return dict(db.execute(
        select(Booking.event_id, func.coalesce(func.sum(Booking.party_size), 0))
        .where(Booking.event_id.in_(event_ids), Booking.status.in_(ACTIVE)).group_by(Booking.event_id)
    ).all())


def _bookable_stmt():
    return (select(Event, BusinessProfile)
            .join(BusinessProfile, BusinessProfile.id == Event.host_business_id)
            .join(User, User.id == BusinessProfile.user_id)
            .where(Event.status == "published", User.status == "active"))


def _event_card(e: Event, b: BusinessProfile, *, taken: int, discount: Decimal, stamps: int,
                tiers: dict[uuid.UUID, StampTier], mine: Booking | None, followed: set[uuid.UUID]) -> dict[str, Any]:
    min_tier = tiers.get(e.min_tier_id) if e.min_tier_id else None
    return {
        "id": e.id, "title_en": e.title_en, "title_ar": e.title_ar, "description_en": e.description_en,
        "description_ar": e.description_ar, "type": e.type, "interests": e.interests, "area": e.area,
        "location_text": e.location_text, "lat": e.lat, "lng": e.lng, "starts_at": e.starts_at, "ends_at": e.ends_at,
        "duration_minutes": e.duration_minutes, "family_friendly": e.family_friendly, "min_age": e.min_age,
        "accessibility_notes_en": e.accessibility_notes_en, "accessibility_notes_ar": e.accessibility_notes_ar,
        "gives_stamp": e.gives_stamp,
        "host": {"id": b.id, "name_en": b.name_en, "name_ar": b.name_ar, "category": b.category,
                 "cover_url": b.cover_url, "logo_url": b.logo_url},
        "from_your_producers": b.id in followed,
        "base_price_aed": money(e.base_price_aed),
        "discount_percent": discount,
        "your_price_aed": price_for(e.base_price_aed, discount),
        "capacity": e.capacity,
        "seats_left": max(e.capacity - taken, 0),
        "min_tier": visitors.tier_out(min_tier),
        "locked": bool(min_tier and stamps < min_tier.min_stamps),
        "started": e.starts_at <= now_utc(),
        "my_booking": _mine_out(mine) if mine else None,
    }


def _mine_out(bk: Booking) -> dict[str, Any]:
    return {"id": bk.id, "ticket_code": bk.ticket_code, "party_size": bk.party_size, "status": bk.status,
            "total_aed": bk.total_aed}


def _context(db: Session, holder: PassportHolder | None):
    stamps, tier, next_tier = visitors.standing(db, holder)
    tiers = {t.id: t for t in db.scalars(select(StampTier)).all()}
    followed = visitors.followed_ids(db, holder)
    return stamps, tier, next_tier, tiers, followed


def _my_active(db: Session, holder: PassportHolder | None, event_ids: list[uuid.UUID]) -> dict[uuid.UUID, Booking]:
    if holder is None or not event_ids:
        return {}
    return {b.event_id: b for b in db.scalars(
        select(Booking).where(Booking.passport_holder_id == holder.id, Booking.event_id.in_(event_ids),
                              Booking.status.in_(ACTIVE)))}


def calendar(db: Session, holder: PassportHolder | None, *, from_: date | None, to: date | None, type_: str | None,
             area: str | None, interest: str | None, family: bool, page: int, page_size: int,
             business_id: uuid.UUID | None = None) -> dict[str, Any]:
    """Upcoming published events with this visitor's price, seats left and their own booking."""
    stamps, tier, next_tier, tiers, followed = _context(db, holder)
    discount = tier.discount_percent if tier else Decimal("0")
    stmt = _bookable_stmt().where(Event.ends_at >= (dubai_day_start(from_) if from_ else now_utc()))
    if to:
        stmt = stmt.where(Event.starts_at < dubai_day_after(to))
    if type_:
        stmt = stmt.where(Event.type == type_)
    if area:
        stmt = stmt.where(Event.area == area)
    if interest:
        stmt = stmt.where(Event.interests.any(interest))
    if family:
        stmt = stmt.where(Event.family_friendly.is_(True))
    if business_id:
        stmt = stmt.where(Event.host_business_id == business_id)
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.execute(stmt.order_by(Event.starts_at).offset((page - 1) * page_size).limit(page_size)).all()
    ids = [e.id for e, _ in rows]
    taken, mine = seats_taken(db, ids), _my_active(db, holder, ids)
    return {
        "passport": {"stamps": stamps, "tier": visitors.tier_out(tier), "next_tier": visitors.tier_out(next_tier)},
        "items": [_event_card(e, b, taken=taken.get(e.id, 0), discount=discount, stamps=stamps, tiers=tiers,
                              mine=mine.get(e.id), followed=followed) for e, b in rows],
        "total": total, "page": page, "page_size": page_size,
    }


def event_detail(db: Session, holder: PassportHolder | None, event_id: uuid.UUID) -> dict[str, Any]:
    row = db.execute(_bookable_stmt().where(Event.id == event_id)).first()
    if row is None:
        raise not_found("event")
    e, b = row
    stamps, tier, _, tiers, followed = _context(db, holder)
    return _event_card(e, b, taken=seats_taken(db, [e.id]).get(e.id, 0),
                       discount=tier.discount_percent if tier else Decimal("0"), stamps=stamps, tiers=tiers,
                       mine=_my_active(db, holder, [e.id]).get(e.id), followed=followed)


def _ticket_code(db: Session) -> str:
    while True:
        code = "TK-" + "".join(secrets.choice(REF_ALPHABET) for _ in range(7))
        if db.scalar(select(Booking.id).where(Booking.ticket_code == code)) is None:
            return code


def book(db: Session, holder: PassportHolder, event_id: uuid.UUID, party_size: int, name: str | None) -> Booking:
    # Lock the event row so two visitors can't take the last seats at once.
    row = db.execute(_bookable_stmt().where(Event.id == event_id).with_for_update(of=Event)).first()
    if row is None:
        raise not_found("event")
    e, b = row
    if e.starts_at <= now_utc():
        raise ApiError(409, "EVENT_NOT_BOOKABLE")
    stamps, tier, _ = visitors.standing(db, holder)
    if e.min_tier_id:
        need = db.get(StampTier, e.min_tier_id)
        if need and stamps < need.min_stamps:
            raise ApiError(403, "TIER_REQUIRED", tier=need.name_en or need.name_ar, stamps=need.min_stamps)
    if _my_active(db, holder, [e.id]):
        raise ApiError(409, "ALREADY_BOOKED")
    left = e.capacity - seats_taken(db, [e.id]).get(e.id, 0)
    if party_size > left:
        raise ApiError(409, "EVENT_FULL", left=max(left, 0))
    discount = tier.discount_percent if tier else Decimal("0")
    unit = price_for(e.base_price_aed, discount)
    if name:
        holder.display_name = name.strip()
    bk = Booking(event_id=e.id, passport_holder_id=holder.id, party_size=party_size,
                 tier_id_at_booking=tier.id if tier else None, discount_percent_applied=discount, unit_price_aed=unit,
                 total_aed=money(unit * party_size), ticket_code=_ticket_code(db), status="booked")
    db.add(bk)
    # Booking with a producer is a reason to hear from them: follow (as a manual follow until they check in).
    visitors._follow(db, holder, b.id, "manual")
    db.commit()
    return bk


def my_bookings(db: Session, holder: PassportHolder | None) -> list[dict[str, Any]]:
    if holder is None:
        return []
    rows = db.execute(
        select(Booking, Event, BusinessProfile)
        .join(Event, Event.id == Booking.event_id)
        .join(BusinessProfile, BusinessProfile.id == Event.host_business_id)
        .where(Booking.passport_holder_id == holder.id)
        .order_by(Event.starts_at)
    ).all()
    now = now_utc()
    return [{**_mine_out(bk), "unit_price_aed": bk.unit_price_aed, "discount_percent_applied": bk.discount_percent_applied,
             "checked_in_at": bk.checked_in_at, "booked_at": bk.created_at, "upcoming": e.ends_at >= now,
             "can_cancel": bk.status == "booked" and e.starts_at > now,
             "event": {"id": e.id, "title_en": e.title_en, "title_ar": e.title_ar, "type": e.type, "area": e.area,
                       "location_text": e.location_text, "lat": e.lat, "lng": e.lng, "starts_at": e.starts_at,
                       "ends_at": e.ends_at, "gives_stamp": e.gives_stamp, "status": e.status},
             "host": {"id": b.id, "name_en": b.name_en, "name_ar": b.name_ar}}
            for bk, e, b in rows]


def cancel(db: Session, holder: PassportHolder | None, booking_id: uuid.UUID) -> Booking:
    bk = db.scalar(select(Booking).where(Booking.id == booking_id, Booking.passport_holder_id == (
        holder.id if holder else None)).with_for_update())
    if bk is None:
        raise not_found("booking")
    e = db.get(Event, bk.event_id)
    if bk.status != "booked" or e.starts_at <= now_utc():
        raise ApiError(409, "NOT_ALLOWED_IN_STATE", status=bk.status)
    bk.status = "cancelled"
    db.commit()
    return bk
