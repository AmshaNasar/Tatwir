from datetime import datetime, time, timedelta
from decimal import Decimal

import pytest

from app.services.common import DUBAI, dubai_today
from tests import factories as f

pytestmark = pytest.mark.anyio

URL = "/api/v1/public/planner"
OPEN = {d: [{"open": "08:00", "close": "21:00"}] for d in ("mon", "tue", "wed", "thu", "fri", "sat", "sun")}


def at(day, hour):
    return datetime.combine(day, time(hour), tzinfo=DUBAI)


def place(db, name, lat="23.12", lng="53.77", category="farm", hours=OPEN, welcomes=True):
    _, b = f.business(db, name_en=name)
    b.lat, b.lng, b.category, b.opening_hours, b.welcomes_visitors = Decimal(lat), Decimal(lng), category, hours, welcomes
    db.commit()
    return b


def event_on(db, host, day, hour, **kw):
    start = at(day, hour)
    return f.event(db, host, starts_at=start, ends_at=start + timedelta(hours=2), duration_minutes=120,
                   lat=host.lat, lng=host.lng, **kw)


async def test_plan_uses_real_events_and_open_places(client, db):
    day = dubai_today() + timedelta(days=3)
    farm = place(db, "Palm Grove")
    place(db, "Pottery House", category="crafts")
    tour = event_on(db, farm, day, 9, base_price_aed=Decimal("50"), title_en="Harvest morning")
    d = (await client.get(URL, params={"start": str(day), "days": 1, "adults": 2, "children": "8",
                                       "interests": "farms_food", "area": "liwa"})).json()
    assert d["party"] == 3 and d["youngest"] == 8
    slots = {s["slot"]: s["activity"] for s in d["days"][0]["slots"]}
    assert slots["morning"]["kind"] == "event" and slots["morning"]["id"] == str(tour.id)
    assert slots["morning"]["cost_aed"] == "150.00" and d["total_aed"] == "150.00"
    assert slots["afternoon"]["kind"] == "place"
    used = [a["key"] for a in slots.values() if a]
    assert len(used) == len(set(used))  # nothing twice


async def test_children_and_age_limits(client, db):
    day = dubai_today() + timedelta(days=3)
    farm = place(db, "Palm Grove")
    event_on(db, farm, day, 9, min_age=12, title_en="Dune bashing")
    event_on(db, farm, day, 13, family_friendly=False, title_en="Adults only")
    d = (await client.get(URL, params={"start": str(day), "days": 1, "children": "6"})).json()
    assert d["events_found"] == 0
    d = (await client.get(URL, params={"start": str(day), "days": 1})).json()
    assert d["events_found"] == 2


async def test_budget_drops_expensive_events(client, db):
    day = dubai_today() + timedelta(days=3)
    farm = place(db, "Palm Grove")
    event_on(db, farm, day, 9, base_price_aed=Decimal("300"))
    d = (await client.get(URL, params={"start": str(day), "days": 1, "adults": 2, "budget": "400"})).json()
    assert d["days"][0]["slots"][0]["activity"]["kind"] == "place" and d["total_aed"] == "0.00"
    assert not d["over_budget"]


async def test_closed_and_appointment_only_places_are_skipped(client, db):
    day = dubai_today() + timedelta(days=3)
    place(db, "By appointment", hours="by_appointment")
    place(db, "Mornings only", hours={k: [{"open": "08:00", "close": "11:00"}] for k in OPEN})
    place(db, "Not open to visitors", welcomes=False)
    d = (await client.get(URL, params={"start": str(day), "days": 1})).json()
    names = {s["slot"]: s["activity"] and s["activity"]["title_en"] for s in d["days"][0]["slots"]}
    assert names == {"morning": "Mornings only", "afternoon": None, "evening": None}


async def test_prefers_nearby_places(client, db):
    day = dubai_today() + timedelta(days=3)
    place(db, "Near Liwa", lat="23.13", lng="53.78")
    place(db, "Far Ruwais", lat="24.11", lng="52.73")
    d = (await client.get(URL, params={"start": str(day), "days": 1, "area": "liwa"})).json()
    first = d["days"][0]["slots"][0]["activity"]
    assert first["title_en"] == "Near Liwa" and first["km_from_previous"] < 5


async def test_validation(client):
    start = str(dubai_today())
    assert (await client.get(URL, params={"start": start, "children": "x"})).status_code == 422
    assert (await client.get(URL, params={"start": start, "children": "30"})).status_code == 422
    assert (await client.get(URL, params={"start": start, "adults": 8, "children": "3,4,5"})).status_code == 422
    assert (await client.get(URL, params={"start": start, "days": 9})).status_code == 422


async def test_plan_page_is_served(client):
    r = await client.get("/plan")
    assert r.status_code == 200 and "Plan a visit to Al Dhafra" in r.text
