"""Gigs, student browsing, applications, collaborations, story sessions, deliverables, ratings."""

import uuid
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.deps import business_active
from app.db import get_db
from app.models import Collaboration, Deliverable, Gig, GigApplication, Rating, StorySession, StudentProfile
from app.models.enums import AREAS, EDUCATION_LEVELS, GIG_STATUSES, PLATFORMS, SKILLS
from app.routers.common import PageParams
from app.schemas.business import (
    ApplicationDecisionIn, ApplicationForBusiness, DeliverableOut, DeliverableReviewIn, GigIn, GigOut, GigPatch,
    InviteIn, RatingIn, SessionActionIn, SessionOut,
)
from app.schemas.common import Page
from app.schemas.views import StudentForBusiness, student_for_business
from app.services import business as biz_svc
from app.services import collaborations as collab_svc
from app.services import gigs as gig_svc
from app.services.common import paginate

router = APIRouter()


def _csv_list(value: str | None, allowed: tuple[str, ...]) -> list[str] | None:
    if not value:
        return None
    items = [v.strip() for v in value.split(",") if v.strip()]
    return [v for v in items if v in allowed] or ["__none__"]


# ------------------------------------------------------------------ gigs

@router.get("/gigs", response_model=list[GigOut])
def list_gigs(status: Literal[GIG_STATUSES] | None = None,  # type: ignore[valid-type]
              ctx=Depends(business_active), db: Session = Depends(get_db)):
    stmt = select(Gig).where(Gig.business_id == ctx[1].id).order_by(Gig.created_at.desc())
    if status:
        stmt = stmt.where(Gig.status == status)
    return list(db.scalars(stmt))


@router.post("/gigs", response_model=GigOut, status_code=201)
def create_gig(data: GigIn, ctx=Depends(business_active), db: Session = Depends(get_db)):
    return gig_svc.create_gig(db, ctx[0], ctx[1], data.model_dump(mode="json") | {
        "fee_aed": data.fee_aed, "commission_percent": data.commission_percent, "deadline": data.deadline})


@router.get("/gigs/{gig_id}", response_model=GigOut)
def get_gig(gig_id: uuid.UUID, ctx=Depends(business_active), db: Session = Depends(get_db)):
    return gig_svc.own_gig(db, ctx[1], gig_id)


@router.patch("/gigs/{gig_id}", response_model=GigOut)
def update_gig(gig_id: uuid.UUID, data: GigPatch, ctx=Depends(business_active), db: Session = Depends(get_db)):
    nullable = {"title_en", "title_ar", "brief_en", "brief_ar", "deadline"}
    raw = data.model_dump(exclude_unset=True, mode="json")
    changes = {k: v for k, v in raw.items() if v is not None or k in nullable}
    for k in ("fee_aed", "commission_percent", "deadline"):
        if k in changes:
            changes[k] = getattr(data, k)
    return gig_svc.update_gig(db, ctx[0], ctx[1], gig_id, changes)


@router.delete("/gigs/{gig_id}", status_code=204)
def delete_gig(gig_id: uuid.UUID, ctx=Depends(business_active), db: Session = Depends(get_db)):
    """Drafts only; use /cancel for open or filled gigs."""
    gig_svc.delete_gig(db, ctx[1], gig_id)
    return Response(status_code=204)


@router.post("/gigs/{gig_id}/open", response_model=GigOut)
def open_gig(gig_id: uuid.UUID, ctx=Depends(business_active), db: Session = Depends(get_db)):
    return gig_svc.open_gig(db, ctx[0], ctx[1], gig_id)


@router.post("/gigs/{gig_id}/cancel", response_model=GigOut)
def cancel_gig(gig_id: uuid.UUID, ctx=Depends(business_active), db: Session = Depends(get_db)):
    return gig_svc.cancel_gig(db, ctx[0], ctx[1], gig_id)


@router.post("/gigs/{gig_id}/invite", status_code=201)
def invite(gig_id: uuid.UUID, data: InviteIn, ctx=Depends(business_active), db: Session = Depends(get_db)):
    app = gig_svc.invite(db, ctx[0], ctx[1], gig_id, data.student_id, data.message)
    return {"id": app.id, "status": app.status, "initiated_by": app.initiated_by}


@router.get("/gigs/{gig_id}/applications", response_model=list[ApplicationForBusiness])
def gig_applications(gig_id: uuid.UUID, ctx=Depends(business_active), db: Session = Depends(get_db)):
    gig = gig_svc.own_gig(db, ctx[1], gig_id)
    rows = db.execute(select(GigApplication, StudentProfile)
                      .join(StudentProfile, StudentProfile.id == GigApplication.student_id)
                      .where(GigApplication.gig_id == gig.id).order_by(GigApplication.created_at)).all()
    return [ApplicationForBusiness(id=a.id, gig_id=a.gig_id, initiated_by=a.initiated_by, message=a.message,
                                   status=a.status, created_at=a.created_at, student=student_for_business(s))
            for a, s in rows]


@router.patch("/applications/{application_id}")
def decide_application(application_id: uuid.UUID, data: ApplicationDecisionIn, ctx=Depends(business_active),
                       db: Session = Depends(get_db)):
    """Accept (creates collaboration, creator code and message thread in one transaction) or reject."""
    app = gig_svc.business_decide(db, ctx[0], ctx[1], application_id, data.status)
    collab = db.scalar(select(Collaboration.id).where(Collaboration.gig_id == app.gig_id,
                                                      Collaboration.student_id == app.student_id))
    return {"id": app.id, "status": app.status, "collaboration_id": collab}


# ------------------------------------------------------------------ students

@router.get("/students", response_model=Page[StudentForBusiness])
def browse_students(skills: str | None = Query(default=None, max_length=200),
                    platforms: str | None = Query(default=None, max_length=200),
                    area: Literal[AREAS] | None = None,  # type: ignore[valid-type]
                    education_level: Literal[EDUCATION_LEVELS] | None = None,  # type: ignore[valid-type]
                    min_rating: Decimal | None = Query(default=None, ge=0, le=5),
                    pg: PageParams = Depends(), ctx=Depends(business_active), db: Session = Depends(get_db)):
    """Active students only. No phone, email, date of birth, enrolment document or guardian details."""
    stmt = biz_svc.browse_students_stmt(_csv_list(skills, SKILLS), _csv_list(platforms, PLATFORMS), area,
                                        education_level, min_rating)
    from app.services.internships import endorsements_for

    page = paginate(db, stmt, pg.page, pg.page_size, transform=student_for_business)
    endorsed = endorsements_for(db, [s.id for s in page["items"]])
    page["items"] = [s.model_copy(update={"endorsements": endorsed.get(s.id, [])}) for s in page["items"]]
    return page


@router.get("/students/{student_id}")
def get_student(student_id: uuid.UUID, ctx=Depends(business_active), db: Session = Depends(get_db)):
    from app.models import PortfolioItem

    s = biz_svc.active_student_or_404(db, student_id)
    portfolio = db.scalars(select(PortfolioItem).where(PortfolioItem.student_id == s.id)
                           .order_by(PortfolioItem.created_at.desc())).all()
    from app.services.internships import endorsements_for

    return {**student_for_business(s).model_copy(update={"endorsements": endorsements_for(db, [s.id]).get(s.id, [])})
            .model_dump(mode="json"),
            "portfolio": [{"id": str(p.id), "title": p.title, "url": p.url, "platform": p.platform,
                           "thumbnail_url": p.thumbnail_url} for p in portfolio]}


# ------------------------------------------------------------------ collaborations

def collaboration_view(db: Session, c: Collaboration, viewer_user_id: uuid.UUID, for_business: bool) -> dict:
    from app.models import BusinessProfile, CreatorCode, MessageThread

    gig = db.get(Gig, c.gig_id)
    sessions = db.scalars(select(StorySession).where(StorySession.collaboration_id == c.id)
                          .order_by(StorySession.created_at)).all()
    deliverables = db.scalars(select(Deliverable).where(Deliverable.collaboration_id == c.id)
                              .order_by(Deliverable.created_at)).all()
    thread_id = db.scalar(select(MessageThread.id).where(MessageThread.collaboration_id == c.id))
    my_rating = db.scalar(select(Rating.stars).where(Rating.collaboration_id == c.id,
                                                     Rating.rater_user_id == viewer_user_id))
    code = db.scalars(select(CreatorCode).where(CreatorCode.student_id == c.student_id,
                                                CreatorCode.business_id == c.business_id)).first()
    out = {
        "id": c.id, "status": c.status, "approved_at": c.approved_at, "created_at": c.created_at,
        "gig": GigOut.model_validate(gig).model_dump(mode="json") if gig else None,
        "story_sessions": [SessionOut.model_validate(s).model_dump(mode="json") for s in sessions],
        "deliverables": [DeliverableOut.model_validate(d).model_dump(mode="json") for d in deliverables],
        "thread_id": thread_id, "my_rating": my_rating, "creator_code": code.code if code else None,
    }
    if for_business:
        out["student"] = student_for_business(db.get(StudentProfile, c.student_id)).model_dump(mode="json")
    else:
        b = db.get(BusinessProfile, c.business_id)
        out["business"] = {"id": b.id, "name_en": b.name_en, "name_ar": b.name_ar, "area": b.area,
                           "logo_url": b.logo_url} if b else None
    return out


@router.get("/collaborations")
def list_collaborations(ctx=Depends(business_active), db: Session = Depends(get_db)):
    collabs = db.scalars(select(Collaboration).where(Collaboration.business_id == ctx[1].id)
                         .order_by(Collaboration.created_at.desc())).all()
    return [collaboration_view(db, c, ctx[0].id, for_business=True) for c in collabs]


@router.patch("/story-sessions/{session_id}", response_model=SessionOut)
def session_action(session_id: uuid.UUID, data: SessionActionIn, ctx=Depends(business_active),
                   db: Session = Depends(get_db)):
    """Confirm the session took place (it completes once the student has also submitted notes), or cancel.
    hide_story / show_story take a story off the public pages or put it back."""
    return collab_svc.business_session_action(db, ctx[0], ctx[1], session_id, data.action)


@router.patch("/deliverables/{deliverable_id}", response_model=DeliverableOut)
def review_deliverable(deliverable_id: uuid.UUID, data: DeliverableReviewIn, ctx=Depends(business_active),
                       db: Session = Depends(get_db)):
    """Approving the last open deliverable approves the collaboration: fee earning, content posts,
    portfolio items and ratings open; the gig is completed."""
    return collab_svc.review_deliverable(db, ctx[0], ctx[1], deliverable_id, data.status, data.feedback)


@router.post("/collaborations/{collab_id}/ratings", status_code=201)
def rate_student(collab_id: uuid.UUID, data: RatingIn, ctx=Depends(business_active), db: Session = Depends(get_db)):
    c = collab_svc.for_business(db, ctx[1], collab_id)
    r = collab_svc.rate(db, ctx[0], c, data.stars, data.comment)
    return {"id": r.id, "stars": r.stars}
