"""Volunteering certificates (brief §9).

A certificate is a snapshot: it covers every volunteer signup that was verified (attended, with
verified_at) at or before `issued_at`. The PDF can therefore be regenerated at any time and always
shows the same events and total. Public verification is by an unguessable code."""

import io
import os
import secrets
import uuid
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.errors import ApiError, not_found
from app.models import BusinessProfile, Certificate, Event, StudentProfile, VolunteerSignup
from app.services.attribution import REF_ALPHABET
from app.services.common import DUBAI, now_utc

CODE_PREFIX = "RAWI-"
CODE_LENGTH = 10  # 31^10 ≈ 8e14 possibilities; the verify endpoint is also rate limited
CERT_DIR = "certificates"


def _new_code(db: Session) -> str:
    for _ in range(10):
        code = CODE_PREFIX + "".join(secrets.choice(REF_ALPHABET) for _ in range(CODE_LENGTH))
        if not db.scalar(select(Certificate.id).where(Certificate.verification_code == code)):
            return code
    raise ApiError(409, "CONFLICT")  # pragma: no cover - astronomically unlikely


def covered_signups(db: Session, student_id: uuid.UUID, as_of: datetime) -> list[tuple[VolunteerSignup, Event, str | None, str | None]]:
    """Verified signups up to `as_of`, oldest event first, with the host's names."""
    return [tuple(r) for r in db.execute(
        select(VolunteerSignup, Event, BusinessProfile.name_en, BusinessProfile.name_ar)
        .join(Event, Event.id == VolunteerSignup.event_id)
        .join(BusinessProfile, BusinessProfile.id == Event.host_business_id)
        .where(VolunteerSignup.student_id == student_id, VolunteerSignup.status == "attended",
               VolunteerSignup.verified_at.is_not(None), VolunteerSignup.verified_at <= as_of,
               VolunteerSignup.hours.is_not(None))
        .order_by(Event.starts_at, Event.id)
    ).all()]


def _total(rows) -> Decimal:
    return sum((s.hours for s, *_ in rows), Decimal("0")).quantize(Decimal("0.1"))


def issue(db: Session, student: StudentProfile) -> tuple[Certificate, bool]:
    """Issue a certificate for all verified hours so far. Returns (certificate, created).
    If nothing changed since the latest certificate, that one is returned instead of a duplicate."""
    now = now_utc()
    rows = covered_signups(db, student.id, now)
    if not rows:
        raise ApiError(409, "NO_VERIFIED_HOURS")
    total = _total(rows)
    latest = db.scalars(select(Certificate).where(Certificate.student_id == student.id)
                        .order_by(Certificate.issued_at.desc())).first()
    if latest is not None and latest.total_hours == total:
        ensure_pdf(db, latest)
        return latest, False
    cert = Certificate(student_id=student.id, total_hours=total, issued_at=now, verification_code=_new_code(db))
    db.add(cert)
    db.flush()
    _write_pdf(db, cert, student, rows)
    db.commit()
    return cert, True


def for_student(db: Session, student: StudentProfile, cert_id: uuid.UUID) -> Certificate:
    c = db.get(Certificate, cert_id)
    if c is None or c.student_id != student.id:
        raise not_found("certificate")
    return c


def _abs_path(rel: str) -> Path:
    root = Path(get_settings().upload_dir).resolve()
    p = (root / rel).resolve()
    if root not in p.parents:  # defence in depth: pdf_path is only ever written by this module
        raise not_found("file")
    return p


def ensure_pdf(db: Session, cert: Certificate) -> Path:
    """Path of the certificate's PDF, generating it if it was never made (e.g. seeded) or went missing."""
    if cert.pdf_path:
        p = _abs_path(cert.pdf_path)
        if p.is_file():
            return p
    student = db.get(StudentProfile, cert.student_id)
    assert student is not None
    path = _write_pdf(db, cert, student, covered_signups(db, cert.student_id, cert.issued_at))
    db.commit()
    return path


def _write_pdf(db: Session, cert: Certificate, student: StudentProfile, rows) -> Path:
    rel = f"{CERT_DIR}/{cert.id}.pdf"
    path = _abs_path(rel)
    path.parent.mkdir(parents=True, exist_ok=True)
    data = render_pdf(student.full_name, cert, rows)
    tmp = path.with_suffix(".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)
    cert.pdf_path = rel
    return path


def verify(db: Session, code: str) -> dict[str, Any]:
    code = (code or "").strip().upper()
    if not code.startswith(CODE_PREFIX) or len(code) > 16:
        raise not_found("certificate")
    cert = db.scalars(select(Certificate).where(Certificate.verification_code == code)).first()
    if cert is None:
        from app.services import internships

        found = internships.verify(db, code)
        if found is None:
            raise not_found("certificate")
        return found
    student = db.get(StudentProfile, cert.student_id)
    assert student is not None
    rows = covered_signups(db, cert.student_id, cert.issued_at)
    # Only what is printed on the certificate itself: no contact details, no date of birth.
    return {
        "valid": True,
        "verification_code": cert.verification_code,
        "full_name": student.full_name,
        "total_hours": cert.total_hours,
        "issued_at": cert.issued_at,
        "events": [{"title_en": e.title_en, "title_ar": e.title_ar, "host_name_en": hn_en, "host_name_ar": hn_ar,
                    "date": e.starts_at.astimezone(DUBAI).date(), "hours": s.hours} for s, e, hn_en, hn_ar in rows],
    }


# ------------------------------------------------------------------ PDF

_FONT_CANDIDATES = (
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "C:/Windows/Fonts/arial.ttf",
    "/Library/Fonts/Arial Unicode.ttf",
)
_font_name: str | None = None


def _font() -> str:
    """A TTF with Arabic glyphs if one is installed (DejaVu in Docker), else Helvetica."""
    global _font_name
    if _font_name is None:
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.ttfonts import TTFont

        _font_name = "Helvetica"
        for candidate in _FONT_CANDIDATES:
            if Path(candidate).is_file():
                try:
                    pdfmetrics.registerFont(TTFont("RawiSans", candidate))
                    _font_name = "RawiSans"
                    break
                except Exception:  # pragma: no cover - unreadable font file
                    continue
    return _font_name


def _shape(text: str | None) -> str:
    """Arabic needs joining forms and right-to-left ordering for reportlab to draw it correctly."""
    if not text:
        return ""
    if not any("\u0600" <= ch <= "\u06ff" for ch in text):
        return text
    import arabic_reshaper
    try:
        from bidi import get_display
    except ImportError:  # pragma: no cover - older python-bidi
        from bidi.algorithm import get_display
    return get_display(arabic_reshaper.reshape(text))


def render_pdf(full_name: str, cert: Certificate, rows) -> bytes:
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    font = _font()
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    c.setTitle(f"Rawi volunteering certificate {cert.verification_code}")
    c.setAuthor("Rawi")
    width, height = A4
    left, right = 56, width - 56
    issued = cert.issued_at.astimezone(DUBAI).date().isoformat()
    verify_url = f"{get_settings().app_base_url}/verify/{cert.verification_code}"

    def header() -> float:
        c.setFont(font, 22)
        c.drawCentredString(width / 2, height - 80, "Rawi Volunteering Certificate")
        c.setFont(font, 16)
        c.drawCentredString(width / 2, height - 104, _shape("شهادة تطوع راوي"))
        return height - 140

    y = header()
    c.setFont(font, 12)
    c.drawString(left, y, "This certifies that")
    y -= 24
    c.setFont(font, 18)
    c.drawString(left, y, _shape(full_name))
    y -= 26
    c.setFont(font, 12)
    c.drawString(left, y, f"completed {cert.total_hours} verified volunteering hours at Rawi heritage events.")
    y -= 36

    def table_head(y: float) -> float:
        c.setFont(font, 10)
        c.drawString(left, y, "Date")
        c.drawString(left + 80, y, "Event")
        c.drawString(left + 330, y, "Host")
        c.drawRightString(right, y, "Hours")
        c.line(left, y - 4, right, y - 4)
        return y - 18

    y = table_head(y)
    for s, e, host_en, host_ar in rows:
        if y < 120:
            c.showPage()
            y = table_head(header())
        c.setFont(font, 10)
        c.drawString(left, y, e.starts_at.astimezone(DUBAI).date().isoformat())
        c.drawString(left + 80, y, _shape((e.title_en or e.title_ar or "")[:45]))
        c.drawString(left + 330, y, _shape((host_en or host_ar or "")[:28]))
        c.drawRightString(right, y, str(s.hours))
        y -= 16
    c.line(left, y + 10, right, y + 10)
    c.setFont(font, 11)
    c.drawRightString(right, y - 6, f"Total: {cert.total_hours} hours")

    c.setFont(font, 10)
    c.drawString(left, 90, f"Issued: {issued}")
    c.drawString(left, 74, f"Verification code: {cert.verification_code}")
    c.drawString(left, 58, f"Verify at: {verify_url}")
    c.showPage()
    c.save()
    return buf.getvalue()
