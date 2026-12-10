import time

import pytest
from sqlalchemy import select

from app.config import get_settings
from app.models import Follow, PassportHolder, Stamp, StampTier
from app.services import qr, visitors
from tests import factories as f

pytestmark = pytest.mark.anyio


@pytest.fixture
def market(db):
    _, dates = f.business(db, name_en="Palm Grove", category="date_grower", area="liwa")
    f.product(db, dates, price="45.00", name_en="Khalas dates", unit="kg")
    f.product(db, dates, price="30.00", name_en="Date syrup")
    _, honey = f.business(db, name_en="Sila Bees", category="family_business", area="sila", welcomes_visitors=True)
    f.product(db, honey, price="80.00", name_en="Sidr honey")
    _, hidden = f.business(db, status="pending", name_en="Not Approved Farm")
    f.product(db, hidden, name_en="Secret dates")
    ed = f.edition(db)
    return {"dates": dates, "honey": honey, "hidden": hidden, "stall": f.stall(db, dates, ed), "edition": ed}


async def test_directory_lists_active_producers_with_products(client, market):
    r = await client.get("/api/v1/public/producers")
    assert r.status_code == 200
    body = r.json()
    names = [i["name_en"] for i in body["items"]]
    assert names == ["Palm Grove", "Sila Bees"] and body["total"] == 2
    palm = body["items"][0]
    assert palm["product_count"] == 2 and palm["saved"] is False and palm["followers"] == 0
    assert {"name_en": "Khalas dates", "name_ar": None, "price_aed": "45.00", "unit": "kg"} in palm["products"]


async def test_directory_search_matches_what_they_sell(client, market):
    r = await client.get("/api/v1/public/producers", params={"q": "honey"})
    assert [i["name_en"] for i in r.json()["items"]] == ["Sila Bees"]
    # pending businesses never show, even when their product matches
    r = await client.get("/api/v1/public/producers", params={"q": "secret"})
    assert r.json()["items"] == []


async def test_directory_filters(client, market):
    r = await client.get("/api/v1/public/producers", params={"category": "date_grower"})
    assert [i["name_en"] for i in r.json()["items"]] == ["Palm Grove"]
    r = await client.get("/api/v1/public/producers", params={"area": "sila"})
    assert [i["name_en"] for i in r.json()["items"]] == ["Sila Bees"]
    r = await client.get("/api/v1/public/producers", params={"visitors_welcome": "true"})
    assert [i["name_en"] for i in r.json()["items"]] == ["Sila Bees"]
    r = await client.get("/api/v1/public/producers", params={"category": "nope"})
    assert r.status_code == 422


async def test_scan_stamps_follows_and_sets_cookie(client, db, market):
    token, _ = qr.generate_token(market["stall"])
    r = await client.get(f"/s/{token}", follow_redirects=False)
    assert r.status_code == 302 and r.headers["location"] == f"/b/{market['dates'].id}?stamped=new"
    cookie = r.headers["set-cookie"]
    assert cookie.startswith(f"{visitors.PASSPORT_COOKIE}=") and "HttpOnly" in cookie

    stamp = db.scalars(select(Stamp)).one()
    assert stamp.source == "stall" and stamp.stall_id == market["stall"].id
    assert stamp.festival_edition_id == market["edition"].id
    follow = db.scalars(select(Follow)).one()
    assert follow.business_id == market["dates"].id and follow.source == "stamp"

    # Scanning again: same visitor (cookie kept by the client), no second stamp, no new cookie.
    r = await client.get(f"/s/{token}", follow_redirects=False)
    assert r.headers["location"].endswith("?stamped=again") and "set-cookie" not in r.headers
    db.expire_all()
    assert len(db.scalars(select(Stamp)).all()) == 1 and len(db.scalars(select(PassportHolder)).all()) == 1


async def test_stale_or_forged_scan_is_refused(client, db, market):
    step = get_settings().qr_step_seconds
    old, _ = qr.generate_token(market["stall"], time.time() - 3 * step)
    for token in (old, "rawi:s:not-a-token", old[:-3] + "xyz"):
        r = await client.get(f"/s/{token}", follow_redirects=False)
        assert r.status_code == 302 and r.headers["location"] == "/producers?scan=expired"
    assert db.scalars(select(Stamp)).all() == [] and db.scalars(select(PassportHolder)).all() == []


async def test_scan_of_inactive_stall_is_refused(client, db, market):
    market["stall"].is_active = False
    db.commit()
    token, _ = qr.generate_token(market["stall"])
    r = await client.get(f"/s/{token}", follow_redirects=False)
    assert r.headers["location"] == "/producers?scan=expired"


async def test_passport_lists_saved_producers_with_level(client, db, market):
    db.add_all([StampTier(name_en="Visitor", min_stamps=1, discount_percent=0, sort_order=0),
                StampTier(name_en="Explorer", min_stamps=5, discount_percent=10, sort_order=1)])
    db.commit()
    r = await client.get("/api/v1/public/passport")
    assert r.json() == {"stamps": 0, "tier": None, "next_tier": None, "producers": []}

    token, _ = qr.generate_token(market["stall"])
    await client.get(f"/s/{token}", follow_redirects=False)
    assert (await client.post(f"/api/v1/public/passport/saved/{market['honey'].id}")).status_code == 204

    p = (await client.get("/api/v1/public/passport")).json()
    assert p["stamps"] == 1
    assert p["tier"]["name_en"] == "Visitor" and p["next_tier"]["name_en"] == "Explorer"
    by_name = {b["name_en"]: b for b in p["producers"]}
    assert by_name["Palm Grove"]["followed_via"] == "stamp" and by_name["Palm Grove"]["stamped_at"]
    assert by_name["Sila Bees"]["followed_via"] == "manual" and by_name["Sila Bees"]["stamped_at"] is None

    cards = (await client.get("/api/v1/public/producers")).json()["items"]
    assert all(c["saved"] for c in cards) and all(c["followers"] == 1 for c in cards)


async def test_unsave_and_manual_then_stamp(client, db, market):
    await client.post(f"/api/v1/public/passport/saved/{market['dates'].id}")
    assert db.scalars(select(Follow)).one().source == "manual"
    token, _ = qr.generate_token(market["stall"])
    await client.get(f"/s/{token}", follow_redirects=False)
    db.expire_all()
    assert db.scalars(select(Follow)).one().source == "stamp"  # the stamp upgrades the manual save

    assert (await client.delete(f"/api/v1/public/passport/saved/{market['dates'].id}")).status_code == 204
    db.expire_all()
    assert db.scalars(select(Follow)).all() == []
    assert len(db.scalars(select(Stamp)).all()) == 1  # the stamp itself is kept


async def test_cannot_save_pending_business(client, market):
    r = await client.post(f"/api/v1/public/passport/saved/{market['hidden'].id}")
    assert r.status_code == 404


async def test_forged_passport_cookie_is_ignored(client, db, market):
    h = f.holder(db)
    db.add(Follow(passport_holder_id=h.id, business_id=market["dates"].id, source="manual"))
    db.commit()
    client.cookies.set(visitors.PASSPORT_COOKIE, f"{h.id}.forgedsignature")
    assert (await client.get("/api/v1/public/passport")).json()["producers"] == []
    client.cookies.set(visitors.PASSPORT_COOKIE, visitors.cookie_value(h))
    assert len((await client.get("/api/v1/public/passport")).json()["producers"]) == 1


async def test_stall_qr_encodes_scan_link(client, db, market):
    from app.models import User
    owner = db.get(User, market["dates"].user_id)
    r = await client.get(f"/api/v1/business/stalls/{market['stall'].id}/qr/current", headers=f.headers(owner))
    assert r.status_code == 200
    body = r.json()
    assert body["scan_url"] == f"{get_settings().app_base_url}/s/{body['token']}"


async def test_producers_page_is_served(client):
    r = await client.get("/producers")
    assert r.status_code == 200 and "Meet the producers" in r.text
