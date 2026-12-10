"""Business profile, products, stalls, student browsing, creator codes and results."""

import uuid
from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import Select, and_, func, select, text
from sqlalchemy.orm import Session

from app.errors import ApiError, not_found
from app.models import (
    BusinessProfile, CodeVisit, CreatorCode, Earning, Order, Product, Stall, StudentProfile, User,
)
from app.services import qr
from app.services.audit import audit
from app.services.common import dubai_day_after, dubai_day_start
from app.services.festivals import current_edition
from app.services.uploads import assert_owned_image


# ------------------------------------------------------------------ profile

def update_profile(db: Session, user: User, profile: BusinessProfile, data: dict[str, Any]) -> BusinessProfile:
    for key in ("logo_url", "cover_url"):
        if key in data:
            assert_owned_image(db, user, data[key])
    if user.status == "active" and ("lat" in data or "lng" in data):
        if data.get("lat", profile.lat) is None or data.get("lng", profile.lng) is None:
            raise ApiError(422, "APPROVAL_REQUIREMENTS_MISSING", missing="lat, lng")
    for k, v in data.items():
        setattr(profile, k, v)
    if not (profile.name_en or profile.name_ar):
        raise ApiError(422, "VALIDATION_ERROR")
    db.commit()
    return profile


# ------------------------------------------------------------------ products

def list_products(db: Session, business: BusinessProfile, available_only: bool = False) -> list[Product]:
    stmt = select(Product).where(Product.business_id == business.id)
    if available_only:
        stmt = stmt.where(Product.is_available)
    return list(db.scalars(stmt.order_by(Product.sort_order, Product.created_at)).all())


def own_product(db: Session, business: BusinessProfile, product_id: uuid.UUID) -> Product:
    p = db.scalars(select(Product).where(Product.id == product_id, Product.business_id == business.id)).first()
    if p is None:
        raise not_found("product")
    return p


def create_product(db: Session, user: User, business: BusinessProfile, data: dict[str, Any]) -> Product:
    assert_owned_image(db, user, data.get("image_url"))
    if data.get("sort_order") is None:
        last = db.scalar(select(func.max(Product.sort_order)).where(Product.business_id == business.id))
        data["sort_order"] = (last + 1) if last is not None else 0
    p = Product(business_id=business.id, **data)
    db.add(p)
    db.commit()
    return p


def update_product(db: Session, user: User, business: BusinessProfile, product_id: uuid.UUID,
                   data: dict[str, Any]) -> Product:
    p = own_product(db, business, product_id)
    if "image_url" in data:
        assert_owned_image(db, user, data["image_url"])
    for k, v in data.items():
        setattr(p, k, v)
    if not (p.name_en or p.name_ar):
        raise ApiError(422, "VALIDATION_ERROR")
    db.commit()
    return p


def delete_product(db: Session, business: BusinessProfile, product_id: uuid.UUID) -> None:
    db.delete(own_product(db, business, product_id))
    db.commit()


def reorder_products(db: Session, business: BusinessProfile, ids: list[uuid.UUID]) -> list[Product]:
    products = {p.id: p for p in list_products(db, business)}
    if set(ids) != set(products) or len(ids) != len(products):
        raise ApiError(422, "VALIDATION_ERROR")
    for i, pid in enumerate(ids):
        products[pid].sort_order = i
    db.commit()
    return list_products(db, business)


# ------------------------------------------------------------------ stalls

def register_stall(db: Session, user: User, business: BusinessProfile, stall_label: str) -> Stall:
    ed = current_edition(db)
    if ed is None:
        raise ApiError(409, "NO_CURRENT_EDITION")
    if db.scalar(select(Stall.id).where(Stall.business_id == business.id, Stall.festival_edition_id == ed.id)):
        raise ApiError(409, "STALL_EXISTS")
    s = Stall(business_id=business.id, festival_edition_id=ed.id, stall_label=stall_label, qr_secret=qr.new_secret())
    db.add(s)
    db.flush()
    audit(db, user.id, "stall.registered", "stall", s.id, {"festival_edition_id": ed.id})
    db.commit()
    return s


def own_stall(db: Session, business: BusinessProfile, stall_id: uuid.UUID) -> Stall:
    s = db.scalars(select(Stall).where(Stall.id == stall_id, Stall.business_id == business.id)).first()
    if s is None:
        raise not_found("stall")
    return s


def current_qr(db: Session, business: BusinessProfile, stall_id: uuid.UUID) -> dict[str, Any]:
    s = own_stall(db, business, stall_id)
    if not s.is_active:
        raise ApiError(409, "NOT_ALLOWED_IN_STATE", status="inactive")
    token, expires_in = qr.generate_token(s)
    url = qr.scan_url(token)
    return {"token": token, "scan_url": url, "expires_in": expires_in, "png_data_url": qr.png_data_url(url)}


# ------------------------------------------------------------------ students (for businesses)

def browse_students_stmt(skills: list[str] | None, platforms: list[str] | None, area: str | None,
                         education_level: str | None, min_rating: Decimal | None) -> Select:
    stmt = (select(StudentProfile).join(User, User.id == StudentProfile.user_id).where(User.status == "active"))
    if skills:
        stmt = stmt.where(StudentProfile.skills.overlap(skills))
    if platforms:
        stmt = stmt.where(StudentProfile.platforms.overlap(platforms))
    if area:
        stmt = stmt.where(StudentProfile.home_area == area)
    if education_level:
        stmt = stmt.where(StudentProfile.education_level == education_level)
    if min_rating is not None:
        stmt = stmt.where(StudentProfile.rating_avg >= min_rating)
    return stmt.order_by(StudentProfile.rating_avg.desc(), StudentProfile.full_name)


def active_student_or_404(db: Session, student_id: uuid.UUID) -> StudentProfile:
    s = db.scalars(select(StudentProfile).join(User, User.id == StudentProfile.user_id)
                   .where(StudentProfile.id == student_id, User.status == "active")).first()
    if s is None:
        raise not_found("student")
    return s


# ------------------------------------------------------------------ codes & results

def codes_for_business(db: Session, business: BusinessProfile) -> list[dict[str, Any]]:
    visits = (select(func.count()).select_from(CodeVisit).where(CodeVisit.creator_code_id == CreatorCode.id)
              .correlate(CreatorCode).scalar_subquery())
    confirmed = and_(Order.creator_code_id == CreatorCode.id, Order.status.in_(("confirmed", "fulfilled")))
    orders = select(func.count()).select_from(Order).where(confirmed).correlate(CreatorCode).scalar_subquery()
    revenue = (select(func.coalesce(func.sum(Order.total_aed), 0)).where(confirmed)
               .correlate(CreatorCode).scalar_subquery())
    commission = (select(func.coalesce(func.sum(Earning.amount_aed), 0))
                  .join(Order, Order.id == Earning.order_id)
                  .where(Order.creator_code_id == CreatorCode.id, Earning.type == "commission",
                         Earning.status != "void").correlate(CreatorCode).scalar_subquery())
    rows = db.execute(
        select(CreatorCode, StudentProfile.full_name, visits, orders, revenue, commission)
        .join(StudentProfile, StudentProfile.id == CreatorCode.student_id)
        .where(CreatorCode.business_id == business.id).order_by(CreatorCode.created_at)
    ).all()
    return [{"id": c.id, "code": c.code, "student_id": c.student_id, "student_name": name,
             "commission_percent": c.commission_percent, "is_active": c.is_active, "visits": v,
             "confirmed_orders": o, "revenue_aed": Decimal(r).quantize(Decimal("0.01")),
             "commission_aed": Decimal(cm).quantize(Decimal("0.01"))}
            for c, name, v, o, r, cm in rows]


def stats(db: Session, business: BusinessProfile, from_: date | None, to: date | None) -> dict[str, Any]:
    p = {"b": business.id, "f": dubai_day_start(from_) if from_ else None, "t": dubai_day_after(to) if to else None}

    def rng(col: str) -> str:
        return (f"(CAST(:f AS timestamptz) IS NULL OR {col} >= CAST(:f AS timestamptz)) AND "
                f"(CAST(:t AS timestamptz) IS NULL OR {col} < CAST(:t AS timestamptz))")

    def rows(sql: str) -> list[dict[str, Any]]:
        out = []
        for r in db.execute(text(sql), p).all():
            d = dict(r._mapping)
            out.append({k: (v.isoformat() if isinstance(v, date) else str(v) if isinstance(v, Decimal | uuid.UUID)
                            else v) for k, v in d.items()})
        return out

    return {
        "stamps_per_day": rows(f"""
            SELECT (sp.stamped_at AT TIME ZONE 'Asia/Dubai')::date AS day, COUNT(*) AS stamps
            FROM stamps sp JOIN stalls st ON st.id = sp.stall_id
            WHERE sp.source = 'stall' AND st.business_id = :b AND {rng('sp.stamped_at')} GROUP BY 1 ORDER BY 1"""),
        "followers_total": db.execute(text("SELECT COUNT(*) FROM follows WHERE business_id = :b"), p).scalar(),
        "followers_gained": db.execute(text(f"SELECT COUNT(*) FROM follows WHERE business_id = :b AND {rng('created_at')}"),
                                       p).scalar(),
        "orders_per_day": rows(f"""
            SELECT (created_at AT TIME ZONE 'Asia/Dubai')::date AS day, COUNT(*) AS orders,
                   COUNT(*) FILTER (WHERE status IN ('confirmed','fulfilled')) AS confirmed,
                   COALESCE(SUM(total_aed) FILTER (WHERE status IN ('confirmed','fulfilled')), 0) AS revenue_aed
            FROM orders WHERE business_id = :b AND {rng('created_at')} GROUP BY 1 ORDER BY 1"""),
        "by_creator_code": rows(f"""
            SELECT cc.code, COUNT(o.id) AS orders, COALESCE(SUM(o.total_aed), 0) AS revenue_aed
            FROM creator_codes cc LEFT JOIN orders o ON o.creator_code_id = cc.id
                 AND o.status IN ('confirmed','fulfilled') AND {rng('o.created_at')}
            WHERE cc.business_id = :b GROUP BY cc.code ORDER BY revenue_aed DESC"""),
        "events": rows(f"""
            SELECT e.id AS event_id, e.title_en, e.title_ar, e.starts_at, e.status,
                   COUNT(bk.id) FILTER (WHERE bk.status <> 'cancelled') AS bookings,
                   COALESCE(SUM(bk.party_size) FILTER (WHERE bk.status <> 'cancelled'), 0) AS guests,
                   COUNT(bk.id) FILTER (WHERE bk.status = 'checked_in') AS checked_in
            FROM events e LEFT JOIN bookings bk ON bk.event_id = e.id
            WHERE e.host_business_id = :b AND {rng('e.starts_at')}
            GROUP BY e.id ORDER BY e.starts_at"""),
    }
