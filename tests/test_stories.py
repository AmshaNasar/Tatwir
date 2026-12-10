from datetime import UTC, datetime, timedelta

import pytest

from app.models import Collaboration, StorySession
from tests import factories as f

pytestmark = pytest.mark.anyio

C = "/api/v1/creator"
B = "/api/v1/business"
STORIES = "/api/v1/public/stories"


def collab(db, biz, sp):
    g = f.gig(db, biz, status="filled")
    c = Collaboration(gig_id=g.id, business_id=biz.id, student_id=sp.id, status="story_session")
    db.add(c)
    db.commit()
    return c


def session(db, c, status="scheduled", shared=False, **kw):
    s = StorySession(collaboration_id=c.id, scheduled_at=datetime.now(UTC) - timedelta(days=2),
                     location_text="Farm shop", is_public_location=True, supervisor_name="Staff", status=status,
                     shared_publicly=shared, **kw)
    db.add(s)
    db.commit()
    return s


@pytest.fixture
def setup(db):
    bu, biz = f.business(db, name_en="Palm Grove", area="liwa")
    su, sp = f.student(db, full_name="Sara Al Mansoori")
    return {"bu": bu, "biz": biz, "su": su, "sp": sp, "c": collab(db, biz, sp)}


async def complete(client, setup, s, share, notes="Grandfather dug the falaj."):
    r = await client.patch(f"{C}/story-sessions/{s.id}", headers=f.headers(setup["su"]),
                           json={"notes_en": notes, "heritage_topics": ["water"], "share_publicly": share})
    assert r.status_code == 200 and r.json()["shared_publicly"] is share
    r = await client.patch(f"{B}/story-sessions/{s.id}", headers=f.headers(setup["bu"]), json={"action": "confirm"})
    assert r.json()["status"] == "completed"


async def test_shared_completed_story_is_public(client, db, setup):
    s = session(db, setup["c"])
    await complete(client, setup, s, share=True)
    body = (await client.get(STORIES)).json()
    assert body["total"] == 1 and body["topics"] == {"water": 1}
    story = body["items"][0]
    assert story["notes_en"] == "Grandfather dug the falaj."
    assert story["creator_first_name"] == "Sara"  # first name only
    assert "Mansoori" not in str(story)
    assert story["business"]["name_en"] == "Palm Grove" and story["heritage_topics"] == ["water"]

    page = (await client.get(f"/api/v1/public/businesses/{setup['biz'].id}")).json()
    assert [x["id"] for x in page["stories"]] == [story["id"]]
    card = (await client.get("/api/v1/public/producers")).json()["items"][0]
    assert card["story_count"] == 1


async def test_not_shared_by_default(client, db, setup):
    s = session(db, setup["c"])
    r = await client.patch(f"{C}/story-sessions/{s.id}", headers=f.headers(setup["su"]),
                           json={"notes_en": "Private notes", "heritage_topics": []})
    assert r.json()["shared_publicly"] is False
    await client.patch(f"{B}/story-sessions/{s.id}", headers=f.headers(setup["bu"]), json={"action": "confirm"})
    assert (await client.get(STORIES)).json()["items"] == []


async def test_not_public_until_business_confirms(client, db, setup):
    s = session(db, setup["c"])
    await client.patch(f"{C}/story-sessions/{s.id}", headers=f.headers(setup["su"]),
                       json={"notes_en": "Waiting", "share_publicly": True})
    assert (await client.get(STORIES)).json()["items"] == []


async def test_business_can_hide_and_show(client, db, setup):
    s = session(db, setup["c"])
    await complete(client, setup, s, share=True)
    r = await client.patch(f"{B}/story-sessions/{s.id}", headers=f.headers(setup["bu"]), json={"action": "hide_story"})
    assert r.status_code == 200 and r.json()["hidden_by_business_at"]
    assert (await client.get(STORIES)).json()["items"] == []
    r = await client.patch(f"{B}/story-sessions/{s.id}", headers=f.headers(setup["bu"]), json={"action": "show_story"})
    assert r.json()["hidden_by_business_at"] is None
    assert len((await client.get(STORIES)).json()["items"]) == 1


async def test_other_business_cannot_hide(client, db, setup):
    s = session(db, setup["c"], status="completed", shared=True, notes_en="Story")
    other_user, _ = f.business(db)
    r = await client.patch(f"{B}/story-sessions/{s.id}", headers=f.headers(other_user), json={"action": "hide_story"})
    assert r.status_code == 404


async def test_contact_details_removed_from_public_text(client, db, setup):
    session(db, setup["c"], status="completed", shared=True,
            notes_en="Call me on 050 123 4567 or sara@example.com, I'm @sara.films on insta",
            notes_ar="رقمي ٠٥٠١٢٣٤٥٦٧")
    story = (await client.get(STORIES)).json()["items"][0]
    for leaked in ("123 4567", "sara@example.com", "@sara.films", "٠٥٠١٢٣٤٥٦٧"):
        assert leaked not in (story["notes_en"] + story["notes_ar"])


async def test_suspended_accounts_hide_their_stories(client, db, setup):
    session(db, setup["c"], status="completed", shared=True, notes_en="Story")
    assert len((await client.get(STORIES)).json()["items"]) == 1
    setup["su"].status = "suspended"
    db.commit()
    assert (await client.get(STORIES)).json()["items"] == []


async def test_filters(client, db, setup):
    session(db, setup["c"], status="completed", shared=True, notes_en="Pollinating palms by hand",
            heritage_topics=["dates"])
    _, biz2 = f.business(db, name_en="Sadu House", area="mirfa")
    session(db, collab(db, biz2, setup["sp"]), status="completed", shared=True, notes_en="Weaving goat hair",
            heritage_topics=["crafts"])
    names = lambda r: [i["business"]["name_en"] for i in r.json()["items"]]  # noqa: E731
    assert names(await client.get(STORIES, params={"topic": "crafts"})) == ["Sadu House"]
    assert names(await client.get(STORIES, params={"area": "liwa"})) == ["Palm Grove"]
    assert names(await client.get(STORIES, params={"q": "palms"})) == ["Palm Grove"]
    assert names(await client.get(STORIES, params={"business_id": str(biz2.id)})) == ["Sadu House"]
    assert (await client.get(STORIES, params={"topic": "nope"})).status_code == 422


async def test_stories_page_is_served(client):
    r = await client.get("/stories")
    assert r.status_code == 200 and "Stories of Al Dhafra" in r.text
