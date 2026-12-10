"""Visitors on the website: scan a stall's QR to save that producer, and come back to them all year.

A visitor has no account. The first scan or save creates an anonymous PassportHolder and puts its id
in a signed, httpOnly cookie. The future Liwa Passport app can write to the same tables.

Stamp means follow (concept §05): scanning a stall records a stamp and follows the business.
Saving from a storefront without scanning is a "manual" follow and records no stamp."""

import base64
import hashlib
import hmac
import uuid
from typing import Any

from sqlalchemy import and_, exists, func, or_, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import (
    BusinessProfile, ContentPost, Follow, PassportHolder, Product, Stall, Stamp, StampTier, StudentProfile, User,
)
from app.services import stories as stories_svc
from app.services.common import escape_like, now_utc
from app.services.notifications import first_name

PASSPORT_COOKIE = "rawi_passport"
PASSPORT_COOKIE_DAYS = 365
DEFAULT_NAME = "Web visitor"


# ------------------------------------------------------------------ the anonymous passport cookie

def _sig(holder_id: uuid.UUID) -> str:
    mac = hmac.new(get_settings().jwt_secret.encode(), f"passport:{holder_id}".encode(), hashlib.sha256).digest()
    return base64.urlsafe_b64encode(mac).decode()[:22]


def cookie_value(holder: PassportHolder) -> str:
    return f"{holder.id}.{_sig(holder.id)}"


def holder_from_cookie(db: Session, value: str | None) -> PassportHolder | None:
    if not value or len(value) > 80 or "." not in value:
        return None
    raw_id, sig = value.split(".", 1)
    try:
        holder_id = uuid.UUID(raw_id)
    except ValueError:
        return None
    if not hmac.compare_digest(_sig(holder_id), sig):
        return None
    return db.get(PassportHolder, holder_id)


def ensure_holder(db: Session, value: str | None) -> tuple[PassportHolder, bool]:
    """The cookie's holder, or a new one. The bool says whether the cookie must be (re)set."""
    h = holder_from_cookie(db, value)
    if h is not None:
        return h, False
    h = PassportHolder(display_name=DEFAULT_NAME)
    db.add(h)
    db.flush()
    return h, True


# ------------------------------------------------------------------ stamping and following

def _follow(db: Session, holder: PassportHolder, business_id: uuid.UUID, source: str) -> bool:
    """Follow a business. A stamp upgrades an earlier manual follow. Returns True if it is new."""
    f = db.scalar(select(Follow).where(Follow.passport_holder_id == holder.id, Follow.business_id == business_id))
    if f is None:
        db.add(Follow(passport_holder_id=holder.id, business_id=business_id, source=source))
        return True
    if source == "stamp" and f.source != "stamp":
        f.source = "stamp"
    return False


def stamp_at_stall(db: Session, holder: PassportHolder, stall: Stall) -> bool:
    """One stamp per visitor per stall (a stall belongs to one festival edition). Returns True if new."""
    existing = db.scalar(select(Stamp.id).where(Stamp.passport_holder_id == holder.id, Stamp.stall_id == stall.id,
                                                Stamp.source == "stall"))
    new = existing is None
    if new:
        db.add(Stamp(passport_holder_id=holder.id, business_id=stall.business_id, source="stall", stall_id=stall.id,
                     festival_edition_id=stall.festival_edition_id, stamped_at=now_utc()))
    _follow(db, holder, stall.business_id, "stamp")
    db.commit()
    return new


def save(db: Session, holder: PassportHolder, business: BusinessProfile) -> None:
    _follow(db, holder, business.id, "manual")
    db.commit()


def unsave(db: Session, holder: PassportHolder, business_id: uuid.UUID) -> None:
    f = db.scalar(select(Follow).where(Follow.passport_holder_id == holder.id, Follow.business_id == business_id))
    if f is not None:
        db.delete(f)
    db.commit()


# ------------------------------------------------------------------ the visitor's passport

def _tiers(db: Session) -> list[StampTier]:
    return list(db.scalars(select(StampTier).order_by(StampTier.min_stamps)).all())


def tier_out(t: StampTier | None) -> dict | None:
    if t is None:
        return None
    return {"id": t.id, "name_en": t.name_en, "name_ar": t.name_ar, "min_stamps": t.min_stamps,
            "discount_percent": t.discount_percent}


def standing(db: Session, holder: PassportHolder | None) -> tuple[int, StampTier | None, StampTier | None]:
    """(stamps, level reached, next level). Stamps are never spent: the total decides the level."""
    tiers = _tiers(db)
    stamps = 0
    if holder is not None:
        stamps = db.scalar(select(func.count()).select_from(Stamp).where(Stamp.passport_holder_id == holder.id)) or 0
    reached = [t for t in tiers if t.min_stamps <= stamps]
    ahead = [t for t in tiers if t.min_stamps > stamps]
    return stamps, (reached[-1] if reached else None), (ahead[0] if ahead else None)


def passport(db: Session, holder: PassportHolder | None) -> dict[str, Any]:
    if holder is None:
        return {"stamps": 0, "tier": None, "next_tier": None, "producers": []}
    stamps, tier, next_tier = standing(db, holder)

    rows = db.execute(
        select(BusinessProfile, Follow.source, Follow.created_at)
        .join(Follow, Follow.business_id == BusinessProfile.id)
        .join(User, User.id == BusinessProfile.user_id)
        .where(Follow.passport_holder_id == holder.id, User.status == "active")
        .order_by(Follow.created_at.desc())
    ).all()
    stamped_at = dict(db.execute(
        select(Stamp.business_id, func.min(Stamp.stamped_at))
        .where(Stamp.passport_holder_id == holder.id).group_by(Stamp.business_id)
    ).all())
    ids = [b.id for b, _, _ in rows]
    latest = _latest_posts(db, ids)
    return {
        "stamps": stamps,
        "tier": tier_out(tier),
        "next_tier": tier_out(next_tier),
        "producers": [
            {**_card_fields(b), "followed_via": source, "followed_at": at, "stamped_at": stamped_at.get(b.id),
             "latest_post": latest.get(b.id)}
            for b, source, at in rows
        ],
    }


def followed_ids(db: Session, holder: PassportHolder | None) -> set[uuid.UUID]:
    if holder is None:
        return set()
    return set(db.scalars(select(Follow.business_id).where(Follow.passport_holder_id == holder.id)).all())


# ------------------------------------------------------------------ the public directory

def _card_fields(b: BusinessProfile) -> dict[str, Any]:
    return {"id": b.id, "name_en": b.name_en, "name_ar": b.name_ar, "category": b.category, "area": b.area,
            "story_en": b.story_en, "story_ar": b.story_ar, "logo_url": b.logo_url, "cover_url": b.cover_url,
            "welcomes_visitors": b.welcomes_visitors, "rating_avg": b.rating_avg, "rating_count": b.rating_count}


def _latest_posts(db: Session, business_ids: list[uuid.UUID]) -> dict[uuid.UUID, dict]:
    if not business_ids:
        return {}
    ranked = (
        select(ContentPost, StudentProfile.full_name,
               func.row_number().over(partition_by=ContentPost.business_id,
                                      order_by=ContentPost.posted_at.desc()).label("rn"))
        .join(StudentProfile, StudentProfile.id == ContentPost.student_id)
        .where(ContentPost.business_id.in_(business_ids))
        .subquery()
    )
    out = {}
    for r in db.execute(select(ranked).where(ranked.c.rn == 1)).mappings():
        out[r["business_id"]] = {"platform": r["platform"], "url": r["url"],
                                 "caption_en": r["caption_en"], "caption_ar": r["caption_ar"],
                                 "posted_at": r["posted_at"], "creator_first_name": first_name(r["full_name"])}
    return out


def directory(db: Session, q: str | None, category: str | None, area: str | None,
              visitors_welcome: bool, page: int, page_size: int, holder: PassportHolder | None) -> dict[str, Any]:
    """Active businesses as cards, searchable by name, story or what they sell (e.g. "dates", "honey")."""
    stmt = (select(BusinessProfile).join(User, User.id == BusinessProfile.user_id).where(User.status == "active"))
    if category:
        stmt = stmt.where(BusinessProfile.category == category)
    if area:
        stmt = stmt.where(BusinessProfile.area == area)
    if visitors_welcome:
        stmt = stmt.where(BusinessProfile.welcomes_visitors.is_(True))
    if q and q.strip():
        like = f"%{escape_like(q.strip())}%"
        sells = exists().where(and_(
            Product.business_id == BusinessProfile.id, Product.is_available.is_(True),
            or_(Product.name_en.ilike(like, escape="\\"), Product.name_ar.ilike(like, escape="\\"),
                Product.description_en.ilike(like, escape="\\"))))
        stmt = stmt.where(or_(BusinessProfile.name_en.ilike(like, escape="\\"),
                              BusinessProfile.name_ar.ilike(like, escape="\\"),
                              BusinessProfile.story_en.ilike(like, escape="\\"), sells))

    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    businesses = list(db.scalars(stmt.order_by(BusinessProfile.name_en)
                                 .offset((page - 1) * page_size).limit(page_size)).all())
    ids = [b.id for b in businesses]

    products: dict[uuid.UUID, list[dict]] = {i: [] for i in ids}
    counts: dict[uuid.UUID, int] = {i: 0 for i in ids}
    if ids:
        for p in db.scalars(select(Product).where(Product.business_id.in_(ids), Product.is_available.is_(True))
                            .order_by(Product.business_id, Product.sort_order, Product.name_en)):
            counts[p.business_id] += 1
            if len(products[p.business_id]) < 3:
                products[p.business_id].append({"name_en": p.name_en, "name_ar": p.name_ar,
                                                "price_aed": p.price_aed, "unit": p.unit})
    followers = dict(db.execute(select(Follow.business_id, func.count()).where(Follow.business_id.in_(ids))
                                .group_by(Follow.business_id)).all()) if ids else {}
    saved = followed_ids(db, holder)
    latest = _latest_posts(db, ids)
    story_counts = stories_svc.count_for_businesses(db, ids)

    items = [{**_card_fields(b), "products": products[b.id], "product_count": counts[b.id],
              "story_count": story_counts.get(b.id, 0),
              "followers": followers.get(b.id, 0), "saved": b.id in saved, "latest_post": latest.get(b.id)}
             for b in businesses]
    return {"items": items, "total": total, "page": page, "page_size": page_size}

