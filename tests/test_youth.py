from datetime import timedelta

import pytest
from sqlalchemy import select

from app.models import Earning, NotificationOutbox
from app.services.common import dubai_today
from tests import factories as f

pytestmark = pytest.mark.anyio

B = "/api/v1/business"
C = "/api/v1/creator"
O = "/api/v1/organiser"


def internship_body(**kw):
    today = dubai_today()
    body = {"title_en": "Harvest storyteller", "description_en": "Film the date harvest", "track": "documenting",
            "area": "liwa", "starts_on": str(today - timedelta(days=7)), "ends_on": str(today + timedelta(days=30)),
            "hours_per_week": 10, "seats": 1, "stipend_aed": "1500.00", "supervisor_name": "Umm Khalid",
            "funding_requested": "committee"}
    body.update(kw)
    return body


@pytest.fixture
def world(db):
    org = f.organiser(db)
    bu, biz = f.business(db, name_en="Palm Grove")
    su, sp = f.student(db, full_name="Sara Al Mansoori", home_area="liwa")
    return {"org": org, "bu": bu, "biz": biz, "su": su, "sp": sp}


async def open_internship(client, w, **kw) -> dict:
    r = await client.post(f"{B}/internships", headers=f.headers(w["bu"]), json=internship_body(**kw))
    assert r.status_code == 201 and r.json()["status"] == "draft"
    iid = r.json()["id"]
    r = await client.post(f"{B}/internships/{iid}/submit", headers=f.headers(w["bu"]))
    assert r.json()["status"] == "pending"
    r = await client.post(f"{O}/internships/{iid}/decision", headers=f.headers(w["org"]),
                          json={"decision": "approve", "funding_source": "committee"})
    assert r.status_code == 200 and r.json()["status"] == "open" and r.json()["funding_source"] == "committee"
    return r.json()


async def apply_and_accept(client, w, iid, su=None):
    su = su or w["su"]
    r = await client.post(f"{C}/internships/{iid}/apply", headers=f.headers(su), json={"message": "I love dates"})
    assert r.status_code == 201
    pid = r.json()["id"]
    r = await client.patch(f"{B}/internship-placements/{pid}", headers=f.headers(w["bu"]), json={"decision": "accept"})
    assert r.status_code == 200 and r.json()["status"] == "active"
    return pid


async def test_internship_end_to_end(client, db, world):
    w = world
    i = await open_internship(client, w)
    board = (await client.get(f"{C}/internships", headers=f.headers(w["su"]))).json()
    assert [x["id"] for x in board] == [i["id"]] and board[0]["eligible"] and board[0]["my_status"] is None

    pid = await apply_and_accept(client, w, i["id"])
    r = await client.post(f"{C}/internship-placements/{pid}/logs", headers=f.headers(w["su"]),
                          json={"work_date": str(dubai_today()), "hours": "4", "summary": "Filmed pollination"})
    assert r.status_code == 201
    log_id = r.json()["id"]
    await client.post(f"{C}/internship-placements/{pid}/logs", headers=f.headers(w["su"]),
                      json={"work_date": str(dubai_today() - timedelta(days=1)), "hours": "3", "summary": "Edited the reel"})

    r = await client.patch(f"{B}/internship-logs/{log_id}", headers=f.headers(w["bu"]), json={"decision": "verify"})
    assert r.json()["status"] == "verified"

    r = await client.post(f"{B}/internship-placements/{pid}/complete", headers=f.headers(w["bu"]),
                          json={"note": "Brilliant work"})
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "completed" and body["verified_hours"] == "4.0"  # the unreviewed 3h don't count
    code = body["verification_code"]

    stipend = db.scalars(select(Earning).where(Earning.type == "stipend")).one()
    assert stipend.amount_aed == 1500 and stipend.status == "owed" and stipend.funding_source == "committee"
    r = await client.get(f"{O}/earnings", params={"type": "stipend"}, headers=f.headers(w["org"]))
    assert r.status_code == 200 and len(r.json()["items"]) == 1

    v = (await client.get(f"/api/v1/public/verify/{code}")).json()
    assert v["kind"] == "internship" and v["full_name"] == "Sara Al Mansoori" and v["total_hours"] == "4.0"
    assert v["internship"]["host_name_en"] == "Palm Grove"

    mine = (await client.get(f"{C}/internship-placements", headers=f.headers(w["su"]))).json()
    assert mine[0]["status"] == "completed" and mine[0]["verification_code"] == code


async def test_seats_and_rules(client, db, world):
    w = world
    i = await open_internship(client, w, seats=1)
    await apply_and_accept(client, w, i["id"])
    su2, _ = f.student(db, full_name="Second Student")
    r = await client.post(f"{C}/internships/{i['id']}/apply", headers=f.headers(su2), json={})
    pid2 = r.json()["id"]
    r = await client.patch(f"{B}/internship-placements/{pid2}", headers=f.headers(w["bu"]), json={"decision": "accept"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "INTERNSHIP_FULL"
    r = await client.post(f"{C}/internships/{i['id']}/apply", headers=f.headers(su2), json={})
    assert r.json()["error"]["code"] == "ALREADY_APPLIED"


async def test_cannot_complete_without_verified_hours(client, world):
    w = world
    i = await open_internship(client, w)
    pid = await apply_and_accept(client, w, i["id"])
    r = await client.post(f"{B}/internship-placements/{pid}/complete", headers=f.headers(w["bu"]), json={})
    assert r.status_code == 409 and r.json()["error"]["code"] == "NOTHING_TO_CERTIFY"


async def test_log_dates_must_be_in_range(client, world):
    w = world
    i = await open_internship(client, w)
    pid = await apply_and_accept(client, w, i["id"])
    for d in (dubai_today() + timedelta(days=1), dubai_today() - timedelta(days=30)):
        r = await client.post(f"{C}/internship-placements/{pid}/logs", headers=f.headers(w["su"]),
                              json={"work_date": str(d), "hours": "2", "summary": "Some work"})
        assert r.status_code == 422 and r.json()["error"]["code"] == "LOG_DATE_OUTSIDE_INTERNSHIP"


async def test_min_age(client, db, world):
    w = world
    i = await open_internship(client, w, min_age=18)
    mu, _ = f.student(db, age=15, consent="approved")
    board = (await client.get(f"{C}/internships", headers=f.headers(mu))).json()
    assert board[0]["eligible"] is False
    r = await client.post(f"{C}/internships/{i['id']}/apply", headers=f.headers(mu), json={})
    assert r.json()["error"]["code"] == "TOO_YOUNG"


async def test_minor_guardian_told_on_accept(client, db, world):
    w = world
    i = await open_internship(client, w)
    mu, _ = f.student(db, age=16, consent="approved")
    await apply_and_accept(client, w, i["id"], su=mu)
    keys = db.scalars(select(NotificationOutbox.template_key)).all()
    assert "guardian.internship_accepted" in keys


async def test_only_drafts_editable_and_reject_needs_note(client, world):
    w = world
    r = await client.post(f"{B}/internships", headers=f.headers(w["bu"]), json=internship_body())
    iid = r.json()["id"]
    r = await client.patch(f"{B}/internships/{iid}", headers=f.headers(w["bu"]), json={"seats": 3})
    assert r.json()["seats"] == 3
    await client.post(f"{B}/internships/{iid}/submit", headers=f.headers(w["bu"]))
    r = await client.patch(f"{B}/internships/{iid}", headers=f.headers(w["bu"]), json={"seats": 4})
    assert r.status_code == 409
    r = await client.post(f"{O}/internships/{iid}/decision", headers=f.headers(w["org"]), json={"decision": "reject"})
    assert r.json()["error"]["code"] == "NOTE_REQUIRED"
    r = await client.post(f"{O}/internships/{iid}/decision", headers=f.headers(w["org"]),
                          json={"decision": "reject", "note": "Add a supervisor phone"})
    assert r.json()["status"] == "rejected"
    # Students never see unapproved internships.
    assert (await client.get(f"{C}/internships", headers=f.headers(w["su"]))).json() == []


async def test_other_business_cannot_touch_placements(client, db, world):
    w = world
    i = await open_internship(client, w)
    r = await client.post(f"{C}/internships/{i['id']}/apply", headers=f.headers(w["su"]), json={})
    pid = r.json()["id"]
    other, _ = f.business(db)
    r = await client.patch(f"{B}/internship-placements/{pid}", headers=f.headers(other), json={"decision": "accept"})
    assert r.status_code == 404
    r = await client.get(f"{B}/internships/{i['id']}/placements", headers=f.headers(other))
    assert r.status_code == 404


async def test_closing_rejects_pending_applications(client, world):
    w = world
    i = await open_internship(client, w)
    r = await client.post(f"{C}/internships/{i['id']}/apply", headers=f.headers(w["su"]), json={})
    await client.post(f"{B}/internships/{i['id']}/close", headers=f.headers(w["bu"]))
    mine = (await client.get(f"{C}/internship-placements", headers=f.headers(w["su"]))).json()
    assert mine[0]["status"] == "rejected"
    assert (await client.get(f"{C}/internships", headers=f.headers(w["su"]))).json() == []


# ------------------------------------------------------------------ Youth Ambassadors

async def appoint(client, w, sp, area="liwa"):
    r = await client.post(f"{O}/ambassadors", headers=f.headers(w["org"]),
                          json={"student_id": str(sp.id), "area": area, "citation_en": "Recorded five family stories"})
    assert r.status_code == 201
    return r.json()["id"]


async def test_ambassador_tools(client, db, world):
    w = world
    r = await client.get(f"{C}/ambassador/students", headers=f.headers(w["su"]))
    assert r.status_code == 403 and r.json()["error"]["code"] == "AMBASSADOR_ONLY"
    assert (await client.get(f"{C}/ambassador", headers=f.headers(w["su"]))).json() == {"ambassador": None}

    await appoint(client, w, w["sp"])
    ov = (await client.get(f"{C}/ambassador", headers=f.headers(w["su"]))).json()["ambassador"]
    assert ov["area"] == "liwa"

    _, local = f.student(db, full_name="Hamdan Local", home_area="liwa")
    _, far = f.student(db, full_name="Far Away", home_area="ruwais")
    students = (await client.get(f"{C}/ambassador/students", headers=f.headers(w["su"]))).json()
    assert [s["full_name"] for s in students] == ["Hamdan Local"]  # own area, not themselves
    assert "email" not in students[0] and "phone" not in students[0]

    r = await client.put(f"{C}/ambassador/endorsements/{local.id}", headers=f.headers(w["su"]),
                         json={"note": "Reliable and great on camera"})
    assert r.status_code == 200
    r = await client.put(f"{C}/ambassador/endorsements/{far.id}", headers=f.headers(w["su"]), json={"note": "Nice work"})
    assert r.json()["error"]["code"] == "OUTSIDE_AMBASSADOR_AREA"
    r = await client.put(f"{C}/ambassador/endorsements/{w['sp'].id}", headers=f.headers(w["su"]), json={"note": "Me me me"})
    assert r.json()["error"]["code"] == "CANNOT_MODIFY_SELF"

    page = (await client.get(f"{B}/students", headers=f.headers(w["bu"]))).json()
    hamdan = next(s for s in page["items"] if s["full_name"] == "Hamdan Local")
    assert hamdan["endorsements"] == [{"ambassador_first_name": "Sara", "area": "liwa",
                                       "note": "Reliable and great on camera", "at": hamdan["endorsements"][0]["at"]}]


async def test_ambassador_mentors_interns_in_area(client, db, world):
    w = world
    await appoint(client, w, w["sp"])
    i = await open_internship(client, w, area="liwa")
    iu, _ = f.student(db, full_name="New Intern", home_area="liwa")
    await apply_and_accept(client, w, i["id"], su=iu)
    interns = (await client.get(f"{C}/ambassador/interns", headers=f.headers(w["su"]))).json()
    assert interns[0]["intern_name"] == "New Intern" and interns[0]["needs_check_in"] is True


async def test_ending_role_and_public_page(client, db, world):
    w = world
    aid = await appoint(client, w, w["sp"])
    _, local = f.student(db, full_name="Hamdan Local", home_area="liwa")
    await client.put(f"{C}/ambassador/endorsements/{local.id}", headers=f.headers(w["su"]), json={"note": "Great work"})
    await open_internship(client, w)

    pub = (await client.get("/api/v1/public/youth")).json()
    assert [a["first_name"] for a in pub["ambassadors"]] == ["Sara"]
    assert "Mansoori" not in str(pub["ambassadors"])
    assert pub["internships"][0]["title_en"] == "Harvest storyteller" and "supervisor_name" not in pub["internships"][0]
    assert pub["totals"]["ambassadors"] == 1

    r = await client.post(f"{O}/ambassadors", headers=f.headers(w["org"]),
                          json={"student_id": str(w["sp"].id), "area": "liwa"})
    assert r.status_code == 409  # already an ambassador

    await client.post(f"{O}/ambassadors/{aid}/end", headers=f.headers(w["org"]))
    assert (await client.get("/api/v1/public/youth")).json()["ambassadors"] == []
    page = (await client.get(f"{B}/students", headers=f.headers(w["bu"]))).json()
    assert all(s["endorsements"] == [] for s in page["items"])
    r = await client.get(f"{C}/ambassador/students", headers=f.headers(w["su"]))
    assert r.status_code == 403


async def test_candidates_rank_and_exclude_current(client, db, world):
    w = world
    await appoint(client, w, w["sp"])
    f.student(db, full_name="Someone Else", home_area="liwa")
    cands = (await client.get(f"{O}/ambassadors/candidates", params={"area": "liwa"}, headers=f.headers(w["org"]))).json()
    assert [c["full_name"] for c in cands] == ["Someone Else"]


async def test_youth_page_is_served(client):
    r = await client.get("/youth")
    assert r.status_code == 200 and "youth of Al Dhafra" in r.text
