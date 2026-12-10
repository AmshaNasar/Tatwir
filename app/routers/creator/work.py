"""Gig board, applications, collaborations, story sessions, deliverables, ratings, codes and earnings."""

import uuid
from typing import Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import ratelimit
from app.auth.deps import student_active
from app.db import get_db
from app.models import Collaboration
from app.models.enums import AREAS, EARNING_STATUSES, EARNING_TYPES, PLATFORMS, SKILLS
from app.routers.business.gigs import _csv_list, collaboration_view
from app.routers.common import PageParams
from app.schemas.business import DeliverableOut, GigOut, RatingIn, SessionOut
from app.schemas.creator import ApplicationActionIn, ApplyIn, DeliverablesIn, SessionIn, SessionUpdateIn
from app.services import collaborations as collab_svc
from app.services import creator as svc
from app.services import gigs as gig_svc
from app.services.common import paginate

router = APIRouter()


# ------------------------------------------------------------------ gig board & applications

@router.get("/gigs")
def gig_board(skills: str | None = Query(default=None, max_length=200),
              platforms: str | None = Query(default=None, max_length=200),
              area: Literal[AREAS] | None = None,  # type: ignore[valid-type]
              pg: PageParams = Depends(), ctx=Depends(student_active), db: Session = Depends(get_db)):
    """Open gigs. skills / platforms are comma-separated and match any of the values given."""
    stmt = svc.gig_board_stmt(ctx[1], _csv_list(skills, SKILLS), _csv_list(platforms, PLATFORMS), area)

    def row(r):
        gig, business, my_status = r
        return {**GigOut.model_validate(gig).model_dump(mode="json"), "business": svc.business_brief(business),
                "my_application_status": my_status}

    return paginate(db, stmt, pg.page, pg.page_size, transform=row, scalars=False)


@router.post("/gigs/{gig_id}/apply", status_code=201)
def apply(gig_id: uuid.UUID, data: ApplyIn, ctx=Depends(student_active), db: Session = Depends(get_db)):
    ratelimit.enforce(f"apply:{ctx[0].id}", 30, 3600)
    app = gig_svc.apply(db, ctx[0], ctx[1], gig_id, data.message)
    return {"id": app.id, "gig_id": app.gig_id, "status": app.status, "initiated_by": app.initiated_by}


@router.get("/applications")
def list_applications(ctx=Depends(student_active), db: Session = Depends(get_db)):
    """My applications and invitations (initiated_by = business)."""
    return svc.applications(db, ctx[1])


@router.patch("/applications/{application_id}")
def application_action(application_id: uuid.UUID, data: ApplicationActionIn, ctx=Depends(student_active),
                       db: Session = Depends(get_db)):
    """withdraw my application, or accept / decline an invitation. Accepting creates the collaboration,
    creator code and message thread in one transaction."""
    app = gig_svc.student_action(db, ctx[0], ctx[1], application_id, data.action)
    collab = db.scalar(select(Collaboration.id).where(Collaboration.gig_id == app.gig_id,
                                                      Collaboration.student_id == app.student_id))
    return {"id": app.id, "status": app.status, "collaboration_id": collab}


# ------------------------------------------------------------------ collaborations

@router.get("/collaborations")
def list_collaborations(ctx=Depends(student_active), db: Session = Depends(get_db)):
    collabs = db.scalars(select(Collaboration).where(Collaboration.student_id == ctx[1].id)
                         .order_by(Collaboration.created_at.desc())).all()
    return [collaboration_view(db, c, ctx[0].id, for_business=False) for c in collabs]


@router.get("/collaborations/{collab_id}")
def get_collaboration(collab_id: uuid.UUID, ctx=Depends(student_active), db: Session = Depends(get_db)):
    return collaboration_view(db, collab_svc.for_student(db, ctx[1], collab_id), ctx[0].id, for_business=False)


@router.post("/collaborations/{collab_id}/story-session", response_model=SessionOut, status_code=201)
def schedule_story_session(collab_id: uuid.UUID, data: SessionIn, ctx=Depends(student_active),
                           db: Session = Depends(get_db)):
    """Minors must meet in a public place with a named supervisor (SAFE_MEETING_REQUIRED otherwise);
    their guardian is notified."""
    return collab_svc.schedule_session(db, ctx[0], ctx[1], collab_id, data.scheduled_at, data.location_text,
                                       data.is_public_location, data.supervisor_name)


@router.patch("/story-sessions/{session_id}", response_model=SessionOut)
def update_story_session(session_id: uuid.UUID, data: SessionUpdateIn, ctx=Depends(student_active),
                         db: Session = Depends(get_db)):
    return collab_svc.student_session_update(db, ctx[0], ctx[1], session_id, data.notes_en, data.notes_ar,
                                             data.heritage_topics, cancel=data.action == "cancel",
                                             share_publicly=data.share_publicly)


@router.post("/collaborations/{collab_id}/deliverables", response_model=list[DeliverableOut], status_code=201)
def submit_deliverables(collab_id: uuid.UUID, data: DeliverablesIn, ctx=Depends(student_active),
                        db: Session = Depends(get_db)):
    return collab_svc.submit_deliverables(db, ctx[0], ctx[1], collab_id, [i.model_dump() for i in data.items])


@router.post("/collaborations/{collab_id}/ratings", status_code=201)
def rate_business(collab_id: uuid.UUID, data: RatingIn, ctx=Depends(student_active), db: Session = Depends(get_db)):
    c = collab_svc.for_student(db, ctx[1], collab_id)
    r = collab_svc.rate(db, ctx[0], c, data.stars, data.comment)
    return {"id": r.id, "stars": r.stars}


# ------------------------------------------------------------------ codes & earnings

@router.get("/codes")
def list_codes(ctx=Depends(student_active), db: Session = Depends(get_db)):
    """One code per business, with its share link, visits, confirmed orders and commission."""
    return svc.codes(db, ctx[1])


@router.get("/earnings")
def list_earnings(status: Literal[EARNING_STATUSES] | None = None,  # type: ignore[valid-type]
                  type: Literal[EARNING_TYPES] | None = None,  # type: ignore[valid-type]  # noqa: A002
                  pg: PageParams = Depends(), ctx=Depends(student_active), db: Session = Depends(get_db)):
    page = paginate(db, svc.earnings_stmt(ctx[1], status, type), pg.page, pg.page_size,
                    transform=svc.earning_row, scalars=False)
    return {**page, "summary": svc.earnings_summary(db, ctx[1])}
