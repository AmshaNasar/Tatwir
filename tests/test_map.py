from decimal import Decimal

import pytest

from app.services import visitors
from tests import factories as f

pytestmark = pytest.mark.anyio


async def test_map_lists_producers_and_events(client, db):
    _, farm = f.business(db, name_en="Palm Grove")
    farm.lat, farm.lng = Decimal("23.1"), Decimal("53.7")
    _, hidden = f.business(db, name_en="No location")
    hidden.lat = hidden.lng = None
    pu, pending = f.business(db, name_en="Pending")
    pu.status = "pending"
    pending.lat, pending.lng = Decimal("23.2"), Decimal("53.6")
    db.commit()
    e = f.event(db, farm, base_price_aed=Decimal("40"))
    f.event(db, farm, status="pending")

    d = (await client.get("/api/v1/public/map")).json()
    assert [p["name_en"] for p in d["producers"]] == ["Palm Grove"]
    assert d["producers"][0]["next_event"]["id"] == str(e.id) and d["producers"][0]["yours"] is False
    assert [x["id"] for x in d["events"]] == [str(e.id)] and d["events"][0]["your_price_aed"] == "40.00"


async def test_map_marks_my_businesses(client, db):
    _, farm = f.business(db)
    farm.lat, farm.lng = Decimal("23.1"), Decimal("53.7")
    db.commit()
    h = f.holder(db)
    visitors.save(db, h, farm)
    client.cookies.set(visitors.PASSPORT_COOKIE, visitors.cookie_value(h))
    d = (await client.get("/api/v1/public/map")).json()
    assert d["producers"][0]["yours"] is True


async def test_map_page_allows_only_map_sources(client):
    r = await client.get("/map")
    assert r.status_code == 200 and "Al Dhafra map" in r.text
    csp = r.headers["content-security-policy"]
    assert "https://tile.openstreetmap.org" in csp and "https://unpkg.com" in csp and "unsafe-inline" not in csp
    assert "unpkg" not in (await client.get("/calendar")).headers["content-security-policy"]
