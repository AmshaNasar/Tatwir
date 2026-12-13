"""Public endpoints (no login) and the /r/{code} attribution redirect."""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app import ratelimit
from app.config import get_settings
from app.db import get_db
from app.errors import ApiError
from app.models import BusinessProfile, ContentPost, Event, StudentProfile, User
from app.models.enums import AREAS, BUSINESS_CATEGORIES, EVENT_TYPES, HERITAGE_TOPICS, INTERESTS
from app.routers.common import PageParams
from app.schemas.business import ProductOut
from app.schemas.common import In, Page, Phone
from app.schemas.views import BusinessPublic, EventPublic
from app.schemas.creator import ConsentDecisionIn, ConsentView, VerifyOut
from app.services import attribution
from app.services import certificates as cert_svc
from app.services import consent as consent_svc
from app.services import ambassadors as ambassadors_svc
from app.services import bookings as bookings_svc
from app.services import places as places_svc
from app.services import planner as planner_svc
from app.services import qr
from app.services import stories as stories_svc
from app.services import visitors
from app.services import business as biz_svc
from app.services.common import dubai_day_after, dubai_day_start, escape_like, now_utc, paginate
from app.services.notifications import first_name

router = APIRouter(prefix="/api/v1/public", tags=["public"])
top_level = APIRouter(include_in_schema=False)


def _active_businesses():
    return select(BusinessProfile).join(User, User.id == BusinessProfile.user_id).where(User.status == "active")


@router.get("/businesses", response_model=Page[BusinessPublic])
def list_businesses(category: Literal[BUSINESS_CATEGORIES] | None = None,  # type: ignore[valid-type]
                    area: Literal[AREAS] | None = None,  # type: ignore[valid-type]
                    q: str | None = Query(default=None, max_length=100), pg: PageParams = Depends(),
                    db: Session = Depends(get_db)):
    stmt = _active_businesses()
    if category:
        stmt = stmt.where(BusinessProfile.category == category)
    if area:
        stmt = stmt.where(BusinessProfile.area == area)
    if q:
        like = f"%{escape_like(q.strip())}%"
        stmt = stmt.where(or_(BusinessProfile.name_en.ilike(like, escape="\\"),
                              BusinessProfile.name_ar.ilike(like, escape="\\"),
                              BusinessProfile.story_en.ilike(like, escape="\\")))
    return paginate(db, stmt.order_by(BusinessProfile.name_en), pg.page, pg.page_size)


class PublicPost(BaseModel):
    id: uuid.UUID
    platform: str
    url: str
    caption_en: str | None
    caption_ar: str | None
    posted_at: datetime
    creator_first_name: str


class StorefrontOut(BaseModel):
    business: BusinessPublic
    products: list[ProductOut]
    content_posts: list[PublicPost]
    stories: list[dict]


@router.get("/businesses/{business_id}", response_model=StorefrontOut)
def storefront(business_id: uuid.UUID, db: Session = Depends(get_db)):
    """Profile, available products and recent content posts (creators shown by first name only)."""
    b = attribution.active_business_or_404(db, business_id)
    posts = db.execute(
        select(ContentPost, StudentProfile.full_name).join(StudentProfile, StudentProfile.id == ContentPost.student_id)
        .where(ContentPost.business_id == b.id).order_by(ContentPost.posted_at.desc()).limit(12)
    ).all()
    return StorefrontOut(
        business=BusinessPublic.model_validate(b),
        products=[ProductOut.model_validate(p) for p in biz_svc.list_products(db, b, available_only=True)],
        content_posts=[PublicPost(id=p.id, platform=p.platform, url=p.url, caption_en=p.caption_en,
                                  caption_ar=p.caption_ar, posted_at=p.posted_at, creator_first_name=first_name(n))
                       for p, n in posts],
        stories=stories_svc.list_public(db, business_id=b.id, page_size=6)["items"],
    )


@router.get("/events", response_model=Page[EventPublic])
def list_events(from_: date | None = Query(default=None, alias="from"), to: date | None = None,
                type: Literal[EVENT_TYPES] | None = None,  # type: ignore[valid-type]
                area: Literal[AREAS] | None = None,  # type: ignore[valid-type]
                pg: PageParams = Depends(), db: Session = Depends(get_db)):
    """Published events only. Without ?from= only events that haven't ended are listed."""
    stmt = (select(Event, BusinessProfile.name_en, BusinessProfile.name_ar)
            .join(BusinessProfile, BusinessProfile.id == Event.host_business_id)
            .join(User, User.id == BusinessProfile.user_id)
            .where(Event.status == "published", User.status == "active"))
    stmt = stmt.where(Event.ends_at >= (dubai_day_start(from_) if from_ else now_utc()))
    if to:
        stmt = stmt.where(Event.starts_at < dubai_day_after(to))
    if type:
        stmt = stmt.where(Event.type == type)
    if area:
        stmt = stmt.where(Event.area == area)

    def row(r):
        e, name_en, name_ar = r
        return EventPublic.model_validate(e).model_copy(update={"host_name_en": name_en, "host_name_ar": name_ar})

    return paginate(db, stmt.order_by(Event.starts_at), pg.page, pg.page_size, transform=row, scalars=False)


class OrderLine(In):
    product_id: uuid.UUID
    qty: int = Field(ge=1, le=100)


class PublicOrderIn(In):
    customer_name: str = Field(min_length=2, max_length=100)
    customer_phone: Phone
    items: list[OrderLine] = Field(min_length=1, max_length=50)
    channel: Literal["whatsapp", "pickup", "in_person"] = "whatsapp"
    creator_code: str | None = Field(default=None, max_length=40)


class PublicOrderOut(BaseModel):
    reference: str
    total_aed: Decimal
    whatsapp_url: str | None


@router.post("/businesses/{business_id}/orders", response_model=PublicOrderOut, status_code=201,
             dependencies=[Depends(ratelimit.limit("public_order", 10, 600))])
def place_order(business_id: uuid.UUID, data: PublicOrderIn, request: Request, db: Session = Depends(get_db)):
    """Creator code: from the body, else the rawi_ref cookie; ignored unless it belongs to this business."""
    if not data.customer_phone:
        from app.errors import ApiError
        raise ApiError(422, "INVALID_PHONE")
    order, wa = attribution.create_order(
        db, business_id, data.customer_name, data.customer_phone,
        [line.model_dump() for line in data.items], data.channel, data.creator_code,
        request.cookies.get(attribution.REF_COOKIE),
    )
    return PublicOrderOut(reference=order.reference, total_aed=order.total_aed, whatsapp_url=wa)


# ------------------------------------------------------------------ stories of Al Dhafra

@router.get("/stories")
def list_stories(topic: Literal[HERITAGE_TOPICS] | None = None,  # type: ignore[valid-type]
                 area: Literal[AREAS] | None = None,  # type: ignore[valid-type]
                 business_id: uuid.UUID | None = None, q: str | None = Query(default=None, max_length=100),
                 pg: PageParams = Depends(), db: Session = Depends(get_db)):
    """Heritage notes from completed story sessions that the student shared and the business hasn't hidden.
    Creators by first name only; contact details removed."""
    out = stories_svc.list_public(db, topic=topic, area=area, business_id=business_id, q=q,
                                  page=pg.page, page_size=pg.page_size)
    out["topics"] = stories_svc.topic_counts(db)
    return out


# ------------------------------------------------------------------ year-round calendar and booking (visitors)

class BookingIn(In):
    party_size: int = Field(default=1, ge=1, le=bookings_svc.MAX_PARTY)
    name: str | None = Field(default=None, min_length=2, max_length=100)


def _holder(request: Request, db: Session):
    return visitors.holder_from_cookie(db, request.cookies.get(visitors.PASSPORT_COOKIE))


@router.get("/calendar")
def calendar(request: Request, from_: date | None = Query(default=None, alias="from"), to: date | None = None,
             type: Literal[EVENT_TYPES] | None = None,  # type: ignore[valid-type]
             area: Literal[AREAS] | None = None,  # type: ignore[valid-type]
             interest: Literal[INTERESTS] | None = None,  # type: ignore[valid-type]
             family: bool = False, business_id: uuid.UUID | None = None, pg: PageParams = Depends(),
             db: Session = Depends(get_db)):
    """Upcoming events at this visitor's price (their stamp level's discount), seats left, levels needed,
    and their own ticket. `passport` gives their stamps and level."""
    return bookings_svc.calendar(db, _holder(request, db), from_=from_, to=to, type_=type, area=area,
                                 interest=interest, family=family, page=pg.page, page_size=pg.page_size,
                                 business_id=business_id)


@router.get("/map")
def map_places(request: Request, from_: date | None = Query(default=None, alias="from"), to: date | None = None,
               db: Session = Depends(get_db)):
    """Everything for the Al Dhafra map: producers with a location (opening hours, `yours` if the visitor stamped
    with or saved them, their next event) and upcoming events at this visitor's price."""
    return places_svc.map_data(db, _holder(request, db), from_, to)


@router.get("/planner")
def trip_plan(request: Request, start: date, days: int = Query(default=2, ge=1, le=planner_svc.MAX_DAYS),
              adults: int = Query(default=2, ge=1, le=10), children: str | None = Query(default=None, max_length=60),
              seniors: int = Query(default=0, ge=0, le=10),
              interests: str | None = Query(default=None, max_length=200),
              area: Literal[AREAS] | None = None,  # type: ignore[valid-type]
              budget: Decimal | None = Query(default=None, ge=0, le=1_000_000), accessible: bool = False,
              db: Session = Depends(get_db)):
    """A day-by-day plan from real events and producers. `children` is a comma list of ages, e.g. "6,11";
    `interests` a comma list of heritage, desert_nature, farms_food, crafts, adventure, family."""
    try:
        ages = [int(a) for a in children.split(",") if a.strip()] if children else []
    except ValueError:
        raise ApiError(422, "VALIDATION_ERROR")
    picked = [i for i in (interests or "").split(",") if i in INTERESTS]
    if any(a < 0 or a > 17 for a in ages) or adults + len(ages) + seniors > 10:
        raise ApiError(422, "VALIDATION_ERROR")
    return planner_svc.plan(db, _holder(request, db), start=start, days=days, adults=adults, children=ages,
                            seniors=seniors, interests=picked, area=area, budget=budget, accessible=accessible)


@router.get("/calendar/{event_id}")
def calendar_event(event_id: uuid.UUID, request: Request, db: Session = Depends(get_db)):
    return bookings_svc.event_detail(db, _holder(request, db), event_id)


@router.post("/events/{event_id}/bookings", status_code=201,
             dependencies=[Depends(ratelimit.limit("public_booking", 10, 600))])
def book_event(event_id: uuid.UUID, data: BookingIn, request: Request, response: Response,
               db: Session = Depends(get_db)):
    """Book with this visitor's discount and get a ticket code. The host checks it on arrival, which adds a stamp.
    `name` is what the host sees on their attendee list."""
    holder, new_cookie = visitors.ensure_holder(db, request.cookies.get(visitors.PASSPORT_COOKIE))
    bk = bookings_svc.book(db, holder, event_id, data.party_size, data.name)
    if new_cookie:
        _set_passport_cookie(response, holder)
    return {"id": bk.id, "ticket_code": bk.ticket_code, "party_size": bk.party_size, "status": bk.status,
            "unit_price_aed": bk.unit_price_aed, "discount_percent_applied": bk.discount_percent_applied,
            "total_aed": bk.total_aed}


@router.get("/passport/bookings")
def my_bookings(request: Request, db: Session = Depends(get_db)):
    """This browser's tickets, upcoming and past."""
    return bookings_svc.my_bookings(db, _holder(request, db))


@router.post("/passport/bookings/{booking_id}/cancel",
             dependencies=[Depends(ratelimit.limit("public_booking", 10, 600))])
def cancel_booking(booking_id: uuid.UUID, request: Request, db: Session = Depends(get_db)):
    bk = bookings_svc.cancel(db, _holder(request, db), booking_id)
    return {"id": bk.id, "status": bk.status}


# ------------------------------------------------------------------ youth of Al Dhafra

@router.get("/youth")
def youth(db: Session = Depends(get_db)):
    """Youth Ambassadors (first name only) and open internships."""
    return ambassadors_svc.public_youth(db)


# ------------------------------------------------------------------ meet the producers (visitors, no login)

def _set_passport_cookie(resp: Response, holder) -> None:
    resp.set_cookie(visitors.PASSPORT_COOKIE, visitors.cookie_value(holder),
                    max_age=visitors.PASSPORT_COOKIE_DAYS * 86400, path="/", httponly=True, samesite="lax",
                    secure=get_settings().cookies_secure)


@router.get("/producers")
def producers(request: Request, q: str | None = Query(default=None, max_length=100),
              category: Literal[BUSINESS_CATEGORIES] | None = None,  # type: ignore[valid-type]
              area: Literal[AREAS] | None = None,  # type: ignore[valid-type]
              visitors_welcome: bool = False, pg: PageParams = Depends(), db: Session = Depends(get_db)):
    """Producer cards for the directory. q also matches what they sell, e.g. "dates" or "honey"."""
    holder = visitors.holder_from_cookie(db, request.cookies.get(visitors.PASSPORT_COOKIE))
    return visitors.directory(db, q, category, area, visitors_welcome, pg.page, pg.page_size, holder)


@router.get("/passport")
def my_passport(request: Request, db: Session = Depends(get_db)):
    """This browser's saved producers, stamp count and level. Empty until the visitor scans or saves."""
    return visitors.passport(db, visitors.holder_from_cookie(db, request.cookies.get(visitors.PASSPORT_COOKIE)))


@router.post("/passport/saved/{business_id}", status_code=204,
             dependencies=[Depends(ratelimit.limit("passport_save", 30, 60))])
def save_producer(business_id: uuid.UUID, request: Request, response: Response, db: Session = Depends(get_db)):
    b = attribution.active_business_or_404(db, business_id)
    holder, new_cookie = visitors.ensure_holder(db, request.cookies.get(visitors.PASSPORT_COOKIE))
    visitors.save(db, holder, b)
    if new_cookie:
        _set_passport_cookie(response, holder)


@router.delete("/passport/saved/{business_id}", status_code=204,
               dependencies=[Depends(ratelimit.limit("passport_save", 30, 60))])
def unsave_producer(business_id: uuid.UUID, request: Request, db: Session = Depends(get_db)):
    holder = visitors.holder_from_cookie(db, request.cookies.get(visitors.PASSPORT_COOKIE))
    if holder is not None:
        visitors.unsave(db, holder, business_id)


# ------------------------------------------------------------------ guardian consent & certificate verification

@router.get("/consent/{token}", response_model=ConsentView,
            dependencies=[Depends(ratelimit.limit("consent", 30, 600))])
def view_consent(token: str, db: Session = Depends(get_db)):
    """What the guardian needs to decide. The link is one-time and expires after CONSENT_TOKEN_DAYS."""
    return consent_svc.view_by_token(db, token)


@router.post("/consent/{token}", dependencies=[Depends(ratelimit.limit("consent", 30, 600))])
def decide_consent(token: str, data: ConsentDecisionIn, db: Session = Depends(get_db)):
    c = consent_svc.decide(db, token, data.decision)
    return {"status": c.status}


@router.get("/verify/{code}", response_model=VerifyOut,
            dependencies=[Depends(ratelimit.limit("verify", 30, 60))])
def verify_certificate(code: str, db: Session = Depends(get_db)):
    return cert_svc.verify(db, code)


@top_level.get("/r/{code}")
def referral(code: str, request: Request, db: Session = Depends(get_db)):
    """Log a code visit, remember the code for 30 days, and send the visitor to the storefront."""
    ratelimit.enforce(f"r:{ratelimit.client_ip(request)}", 60, 60)
    cc = attribution.record_visit(db, code, request.headers.get("user-agent"), ratelimit.client_ip(request))
    if cc is None:
        return RedirectResponse("/", status_code=302)
    resp = RedirectResponse(f"/b/{cc.business_id}", status_code=302)
    resp.set_cookie(attribution.REF_COOKIE, cc.code, max_age=attribution.REF_COOKIE_DAYS * 86400, path="/",
                    httponly=True, samesite="lax", secure=get_settings().cookies_secure)
    return resp


DEMO_VISITOR = "Demo visitor"


@top_level.get("/demo/passport", include_in_schema=False)
def demo_passport(db: Session = Depends(get_db)):
    """Demo only (DEMO_MODE=true): use the seeded visitor who already has enough stamps for a discount."""
    from app.models import PassportHolder

    h = db.scalar(select(PassportHolder).where(PassportHolder.display_name == DEMO_VISITOR)) if get_settings().demo_mode else None
    if h is None:
        return RedirectResponse("/calendar", status_code=302)
    resp = RedirectResponse("/calendar?demo=1", status_code=302)
    _set_passport_cookie(resp, h)
    return resp


@top_level.get("/s/{token}")
def scan_stall(token: str, request: Request, db: Session = Depends(get_db)):
    """A phone camera opens the stall QR: stamp the visitor's passport, follow the producer, show its storefront.

    The QR rotates every QR_STEP_SECONDS, so a photo of it stops working soon after."""
    ratelimit.enforce(f"s:{ratelimit.client_ip(request)}", 30, 60)
    stall = qr.verify_token(db, token)
    if stall is None:
        return RedirectResponse("/producers?scan=expired", status_code=302)
    try:
        attribution.active_business_or_404(db, stall.business_id)
    except ApiError:
        return RedirectResponse("/producers?scan=expired", status_code=302)
    holder, new_cookie = visitors.ensure_holder(db, request.cookies.get(visitors.PASSPORT_COOKIE))
    new_stamp = visitors.stamp_at_stall(db, holder, stall)
    resp = RedirectResponse(f"/b/{stall.business_id}?stamped={'new' if new_stamp else 'again'}", status_code=302)
    if new_cookie:
        _set_passport_cookie(resp, holder)
    return resp
