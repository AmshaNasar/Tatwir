"""Trip planner (concept §07): a day-by-day plan for a group, built from what is really on.

The visitor gives dates, the group (adults, children's ages, older family members), interests, where they're
staying and a rough budget. Each day has three slots (morning, afternoon, evening). A slot takes the best
upcoming event that starts in it, or else a producer who welcomes visitors and is open then. Scoring favours
the group's interests, places near the previous stop (and near where they stay), the visitor's own producers,
and family-friendly events when children come. Events that don't suit the youngest child, that are kept for a
higher passport level, that are full, or that would break the budget are left out. Prices include the
visitor's passport discount. Each slot also returns alternatives, so the page can swap an activity."""

import math
import uuid
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import BusinessProfile, PassportHolder, User
from app.services import bookings, visitors
from app.services.common import DUBAI, money

SLOTS = (("morning", 6, 12), ("afternoon", 12, 17), ("evening", 17, 23))
WEEK = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
# Where each area's visitors usually stay (town centres), for "where are you staying".
AREA_CENTRES = {"liwa": (23.12, 53.77), "madinat_zayed": (23.69, 53.70), "ghayathi": (23.84, 52.81),
                "ruwais": (24.11, 52.73), "mirfa": (24.10, 53.44), "sila": (24.03, 51.76), "delma": (24.51, 52.31)}
CAT_INTERESTS = {"date_grower": {"farms_food"}, "farm": {"farms_food", "family"}, "food": {"farms_food"},
                 "crafts": {"crafts", "heritage"}, "tour_guide": {"desert_nature", "heritage", "adventure"},
                 "experience": {"desert_nature", "heritage", "family"}, "family_business": {"heritage"}, "other": set()}
MAX_DAYS = 5
MIN_OPEN_HOURS = 2  # a place must be open this long within the slot to be worth the drive
ALTERNATIVES = 3


def km(a: tuple[float, float], b: tuple[float, float]) -> float:
    lat1, lng1, lat2, lng2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lng2 - lng1) / 2) ** 2
    return 6371 * 2 * math.asin(math.sqrt(h))


def drive_minutes(distance_km: float) -> int:
    return 0 if distance_km < 1 else int(round(distance_km / 70 * 60 + 5))


def _open_in(hours: dict | None, day: date, start_h: int, end_h: int) -> str | None:
    """The opening hours that overlap the slot, e.g. "16:00–21:00", or None if closed then."""
    if not isinstance(hours, dict):  # e.g. "by_appointment": no walk-in visits, only their events
        return None
    for s in hours.get(WEEK[day.weekday()], []) or []:
        o, c = int(s["open"][:2]), int(s["close"][:2])
        if min(c, end_h) - max(o, start_h) >= MIN_OPEN_HOURS:
            return f"{s['open']}–{s['close']}"
    return None


def _distance_penalty(here, base, there) -> float:
    """Short hops between stops, and not too far from where the group is staying."""
    p = km(here, there) / 12 if here else 0
    return p + (km(base, there) / 30 if base else 0)


def plan(db: Session, holder: PassportHolder | None, *, start: date, days: int, adults: int, children: list[int],
         seniors: int, interests: list[str], area: str | None, budget: Decimal | None,
         accessible: bool) -> dict[str, Any]:
    days = max(1, min(days, MAX_DAYS))
    party = adults + len(children) + seniors
    youngest = min(children) if children else None
    end = start + timedelta(days=days - 1)
    wanted = set(interests)
    if children:
        wanted.add("family")

    cal = bookings.calendar(db, holder, from_=start, to=end, type_=None, area=None, interest=None, family=False,
                            page=1, page_size=300)
    followed = visitors.followed_ids(db, holder)
    events = []
    for e in cal["items"]:
        local = e["starts_at"].astimezone(DUBAI)
        if e["locked"] or e["my_booking"] is None and e["seats_left"] < party or e["started"]:
            continue
        if youngest is not None and (e["min_age"] or 0) > youngest:
            continue
        if children and not e["family_friendly"]:
            continue
        events.append({**e, "_day": local.date(), "_hour": local.hour})

    places = db.scalars(
        select(BusinessProfile).join(User, User.id == BusinessProfile.user_id)
        .where(User.status == "active", BusinessProfile.welcomes_visitors.is_(True),
               BusinessProfile.lat.is_not(None), BusinessProfile.lng.is_not(None))
    ).all()

    base = AREA_CENTRES.get(area or "")
    spent = Decimal("0")
    used: set[str] = set()
    out_days = []
    prev: tuple[float, float] | None = base

    def score_event(e, here) -> float:
        s = 5 + 3 * len(wanted & set(e["interests"]))
        s += 2 if e["from_your_producers"] else 0
        s += 2 if children and e["family_friendly"] else 0
        return s - _distance_penalty(here, base, (float(e["lat"]), float(e["lng"])))

    def score_place(b, here) -> float:
        s = 1 + 2 * len(wanted & CAT_INTERESTS.get(b.category, set()))
        s += 2 if b.id in followed else 0
        return s - _distance_penalty(here, base, (float(b.lat), float(b.lng)))

    for i in range(days):
        day = start + timedelta(days=i)
        slots = []
        if base:
            prev = base  # each day starts from where the group is staying
        for name, h0, h1 in SLOTS:
            options = []
            for e in events:
                if e["_day"] != day or not (h0 <= e["_hour"] < h1) or f"ev:{e['id']}" in used:
                    continue
                cost = money(Decimal(e["your_price_aed"]) * party)
                if e["my_booking"]:
                    cost = Decimal(e["my_booking"]["total_aed"])
                if budget is not None and not e["my_booking"] and spent + cost > budget:
                    continue
                options.append((score_event(e, prev), "event", e, cost))
            for b in places:
                hours = _open_in(b.opening_hours, day, h0, h1)
                if hours is None or f"pr:{b.id}" in used:
                    continue
                options.append((score_place(b, prev), "place", (b, hours), Decimal("0")))
            options.sort(key=lambda o: -o[0])
            if not options:
                slots.append({"slot": name, "activity": None, "alternatives": []})
                continue
            items = [_item(kind, obj, cost, prev, accessible) for _, kind, obj, cost in options[:ALTERNATIVES + 1]]
            chosen = items[0]
            used.add(chosen["key"])
            spent += Decimal(chosen["cost_aed"])
            prev = (chosen["lat"], chosen["lng"])
            slots.append({"slot": name, "activity": chosen, "alternatives": items[1:]})
        out_days.append({"date": day, "weekday": WEEK[day.weekday()], "slots": slots})

    return {
        "passport": cal["passport"], "party": party, "youngest": youngest, "base": area,
        "base_point": {"lat": base[0], "lng": base[1]} if base else None,
        "days": out_days, "total_aed": money(spent),
        "budget_aed": budget, "over_budget": bool(budget is not None and spent > budget),
        "events_found": len(events),
    }


def _item(kind: str, obj, cost: Decimal, here, accessible: bool) -> dict[str, Any]:
    if kind == "event":
        e = obj
        lat, lng = float(e["lat"]), float(e["lng"])
        d = km(here, (lat, lng)) if here else None
        return {
            "key": f"ev:{e['id']}", "kind": "event", "id": e["id"], "title_en": e["title_en"], "title_ar": e["title_ar"],
            "type": e["type"], "area": e["area"], "host": e["host"], "starts_at": e["starts_at"],
            "duration_minutes": e["duration_minutes"], "lat": lat, "lng": lng, "location_text": e["location_text"],
            "price_per_person_aed": e["your_price_aed"], "base_price_aed": e["base_price_aed"],
            "discount_percent": e["discount_percent"], "cost_aed": cost, "seats_left": e["seats_left"],
            "gives_stamp": e["gives_stamp"], "family_friendly": e["family_friendly"], "min_age": e["min_age"],
            "my_booking": e["my_booking"],
            "access_note": e["accessibility_notes_en"] if accessible else None,
            "km_from_previous": round(d, 1) if d is not None else None,
            "drive_minutes": drive_minutes(d) if d is not None else None,
        }
    b, hours = obj
    lat, lng = float(b.lat), float(b.lng)
    d = km(here, (lat, lng)) if here else None
    return {
        "key": f"pr:{b.id}", "kind": "place", "id": b.id, "title_en": b.name_en, "title_ar": b.name_ar,
        "category": b.category, "area": b.area, "hours": hours, "story_en": b.story_en, "cover_url": b.cover_url,
        "logo_url": b.logo_url, "lat": lat, "lng": lng, "location_text": b.address_text, "cost_aed": Decimal("0"),
        "km_from_previous": round(d, 1) if d is not None else None,
        "drive_minutes": drive_minutes(d) if d is not None else None,
    }
