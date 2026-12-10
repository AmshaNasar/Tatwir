from datetime import timedelta
from decimal import Decimal

import pytest
from sqlalchemy import select

from app.models import Booking, Follow, Stamp, StampTier
from app.services import visitors
from app.services.common import now_utc
from tests import factories as f

pytestmark = pytest.mark.anyio

P = "/api/v1/public"


def tiers(db):
    out = {}
    for i, (name, n, disc) in enumerate([("Visitor", 1, 0), ("Explorer", 5, 10), ("Friend of Liwa", 10, 25)]):
        t = StampTier(name_en=name, min_stamps=n, discount_percent=Decimal(disc), sort_order=i)
        db.add(t)
        out[name] = t
    db.commit()
    return out


def stamped_holder(db, n: int):
    """A visitor with n stall stamps (one stall per business)."""
    from app.models import FestivalEdition

    ed = db.scalar(select(FestivalEdition).where(FestivalEdition.is_current)) or f.edition(db)
    h = f.holder(db)
    for _ in range(n):
        _, b = f.business(db)
        s = f.stall(db, b, ed)
        db.add(Stamp(passport_holder_id=h.id, business_id=b.id, source="stall", stall_id=s.id,
                     festival_edition_id=ed.id, stamped_at=now_utc()))
    db.commit()
    return h


def use(client, h):
    client.cookies.set(visitors.PASSPORT_COOKIE, visitors.cookie_value(h))


async def test_calendar_shows_my_price(client, db):
    tiers(db)
    _, biz = f.business(db, name_en="Palm Grove")
    e = f.event(db, biz, base_price_aed=Decimal("80"))
    f.event(db, biz, status="pending")  # not published: hidden
    f.event(db, biz, starts_in_days=-2)  # over: hidden

    anon = (await client.get(f"{P}/calendar")).json()
    assert [x["id"] for x in anon["items"]] == [str(e.id)]
    assert anon["items"][0]["your_price_aed"] == "80.00" and anon["passport"]["stamps"] == 0

    use(client, stamped_holder(db, 6))
    d = (await client.get(f"{P}/calendar")).json()
    assert d["passport"]["tier"]["name_en"] == "Explorer"
    item = d["items"][0]
    assert item["discount_percent"] == "10.00" and item["your_price_aed"] == "72.00"
    assert item["host"]["name_en"] == "Palm Grove" and item["seats_left"] == 30


async def test_book_get_ticket_and_follow(client, db):
    tiers(db)
    _, biz = f.business(db)
    e = f.event(db, biz, base_price_aed=Decimal("50"), capacity=5)
    h = stamped_holder(db, 5)
    use(client, h)
    r = await client.post(f"{P}/events/{e.id}/bookings", json={"party_size": 3, "name": "Al Hammadi family"})
    assert r.status_code == 201
    t = r.json()
    assert t["ticket_code"].startswith("TK-") and t["total_aed"] == "135.00" and t["discount_percent_applied"] == "10.00"

    bk = db.scalars(select(Booking)).one()
    assert bk.passport_holder_id == h.id and bk.party_size == 3
    db.refresh(h)
    assert h.display_name == "Al Hammadi family"  # what the host sees
    assert db.scalar(select(Follow).where(Follow.passport_holder_id == h.id, Follow.business_id == biz.id)) is not None

    item = (await client.get(f"{P}/calendar")).json()["items"][0]
    assert item["seats_left"] == 2 and item["my_booking"]["ticket_code"] == t["ticket_code"]
    mine = (await client.get(f"{P}/passport/bookings")).json()
    assert mine[0]["ticket_code"] == t["ticket_code"] and mine[0]["can_cancel"] and mine[0]["upcoming"]

    r = await client.post(f"{P}/events/{e.id}/bookings", json={"party_size": 1})
    assert r.status_code == 409 and r.json()["error"]["code"] == "ALREADY_BOOKED"


async def test_first_booking_creates_passport_cookie(client, db):
    _, biz = f.business(db)
    e = f.event(db, biz)
    r = await client.post(f"{P}/events/{e.id}/bookings", json={"party_size": 1})
    assert r.status_code == 201 and visitors.PASSPORT_COOKIE in r.cookies
    mine = (await client.get(f"{P}/passport/bookings")).json()
    assert len(mine) == 1


async def test_capacity_is_enforced(client, db):
    _, biz = f.business(db)
    e = f.event(db, biz, capacity=4)
    f.booking(db, e, f.holder(db), code="TK-AAAA")  # 2 places
    r = await client.post(f"{P}/events/{e.id}/bookings", json={"party_size": 3})
    assert r.status_code == 409 and r.json()["error"]["code"] == "EVENT_FULL"
    assert (await client.post(f"{P}/events/{e.id}/bookings", json={"party_size": 2})).status_code == 201


async def test_cancelled_places_go_back(client, db):
    _, biz = f.business(db)
    e = f.event(db, biz, capacity=2)
    r = await client.post(f"{P}/events/{e.id}/bookings", json={"party_size": 2})
    bid = r.json()["id"]
    assert (await client.get(f"{P}/calendar/{e.id}")).json()["seats_left"] == 0
    r = await client.post(f"{P}/passport/bookings/{bid}/cancel")
    assert r.json()["status"] == "cancelled"
    assert (await client.get(f"{P}/calendar/{e.id}")).json()["seats_left"] == 2
    r = await client.post(f"{P}/passport/bookings/{bid}/cancel")
    assert r.status_code == 409


async def test_only_my_own_bookings(client, db):
    _, biz = f.business(db)
    e = f.event(db, biz)
    other = f.booking(db, e, f.holder(db), code="TK-OTHER")
    use(client, f.holder(db))
    assert (await client.get(f"{P}/passport/bookings")).json() == []
    r = await client.post(f"{P}/passport/bookings/{other.id}/cancel")
    assert r.status_code == 404


async def test_level_locked_event(client, db):
    t = tiers(db)
    _, biz = f.business(db)
    e = f.event(db, biz, min_tier_id=t["Friend of Liwa"].id)
    use(client, stamped_holder(db, 6))
    item = (await client.get(f"{P}/calendar/{e.id}")).json()
    assert item["locked"] and item["min_tier"]["name_en"] == "Friend of Liwa"
    r = await client.post(f"{P}/events/{e.id}/bookings", json={"party_size": 1})
    assert r.status_code == 403 and r.json()["error"]["code"] == "TIER_REQUIRED"

    use(client, stamped_holder(db, 10))
    r = await client.post(f"{P}/events/{e.id}/bookings", json={"party_size": 1})
    assert r.status_code == 201 and r.json()["discount_percent_applied"] == "25.00"


async def test_cannot_book_unpublished_or_started(client, db):
    _, biz = f.business(db)
    pending = f.event(db, biz, status="pending")
    started = f.event(db, biz, starts_in_days=-0.05)  # started an hour ago, still running
    assert (await client.post(f"{P}/events/{pending.id}/bookings", json={})).status_code == 404
    r = await client.post(f"{P}/events/{started.id}/bookings", json={})
    assert r.status_code == 409 and r.json()["error"]["code"] == "EVENT_NOT_BOOKABLE"


async def test_check_in_stamps_and_follows(client, db):
    tiers(db)
    bu, biz = f.business(db)
    e = f.event(db, biz, starts_in_days=1)
    r = await client.post(f"{P}/events/{e.id}/bookings", json={"party_size": 2})
    code = r.json()["ticket_code"]
    e.starts_at = now_utc() - timedelta(minutes=10)  # it's the day: the host checks the ticket
    db.commit()
    r = await client.post(f"/api/v1/business/events/{e.id}/checkin", headers=f.headers(bu), json={"ticket_code": code})
    assert r.status_code == 200 and r.json()["status"] == "checked_in"
    p = (await client.get(f"{P}/passport")).json()
    assert p["stamps"] == 1 and p["producers"][0]["followed_via"] == "stamp"


async def test_filters_and_host_filter(client, db):
    _, a = f.business(db)
    _, b = f.business(db)
    crafts = f.event(db, a, type="workshop", interests=["crafts"], area="ruwais", family_friendly=False)
    farm = f.event(db, b, starts_in_days=40)
    ids = lambda d: [x["id"] for x in d["items"]]  # noqa: E731
    assert ids((await client.get(f"{P}/calendar", params={"interest": "crafts"})).json()) == [str(crafts.id)]
    assert ids((await client.get(f"{P}/calendar", params={"family": "true"})).json()) == [str(farm.id)]
    assert ids((await client.get(f"{P}/calendar", params={"area": "ruwais"})).json()) == [str(crafts.id)]
    assert ids((await client.get(f"{P}/calendar", params={"business_id": str(b.id)})).json()) == [str(farm.id)]
    to = (now_utc() + timedelta(days=10)).date().isoformat()
    assert ids((await client.get(f"{P}/calendar", params={"to": to})).json()) == [str(crafts.id)]


async def test_calendar_page_is_served(client):
    r = await client.get("/calendar")
    assert r.status_code == 200 and "What's on across Al Dhafra" in r.text


async def test_demo_passport_only_in_demo_mode(client, db, monkeypatch):
    from app.config import get_settings

    f.holder(db, name="Demo visitor")
    monkeypatch.setattr(get_settings(), "demo_mode", False)
    r = await client.get("/demo/passport", follow_redirects=False)
    assert r.status_code == 302 and visitors.PASSPORT_COOKIE not in r.cookies
    monkeypatch.setattr(get_settings(), "demo_mode", True)
    r = await client.get("/demo/passport", follow_redirects=False)
    assert r.headers["location"] == "/calendar?demo=1" and visitors.PASSPORT_COOKIE in r.cookies
