"""The Al Dhafra map (concept §07): everything in one place, with the visitor's own price and businesses.

Producers with a location, and upcoming published events (priced for this visitor's stamp level).
Businesses the visitor stamped with or saved are marked `yours`."""

from datetime import date
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import BusinessProfile, Event, PassportHolder, User
from app.services import bookings, visitors

MAX_EVENTS = 300


def map_data(db: Session, holder: PassportHolder | None, from_: date | None, to: date | None) -> dict[str, Any]:
    followed = visitors.followed_ids(db, holder)
    cal = bookings.calendar(db, holder, from_=from_, to=to, type_=None, area=None, interest=None, family=False,
                            page=1, page_size=MAX_EVENTS)
    next_event: dict = {}
    for e in cal["items"]:
        next_event.setdefault(e["host"]["id"], {"id": e["id"], "title_en": e["title_en"], "title_ar": e["title_ar"],
                                               "starts_at": e["starts_at"]})
    events_count = dict(db.execute(
        select(Event.host_business_id, func.count()).where(Event.status == "published")
        .group_by(Event.host_business_id)).all())
    rows = db.scalars(
        select(BusinessProfile).join(User, User.id == BusinessProfile.user_id)
        .where(User.status == "active", BusinessProfile.lat.is_not(None), BusinessProfile.lng.is_not(None))
        .order_by(BusinessProfile.name_en)
    ).all()
    producers = [{
        "id": b.id, "name_en": b.name_en, "name_ar": b.name_ar, "category": b.category, "area": b.area,
        "lat": b.lat, "lng": b.lng, "address_text": b.address_text, "opening_hours": b.opening_hours,
        "welcomes_visitors": b.welcomes_visitors, "story_en": b.story_en, "cover_url": b.cover_url,
        "logo_url": b.logo_url, "yours": b.id in followed, "next_event": next_event.get(b.id),
        "events": events_count.get(b.id, 0),
    } for b in rows]
    return {"passport": cal["passport"], "producers": producers, "events": cal["items"]}
