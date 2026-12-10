"""Rotating stall QR, TOTP-style (brief §6).

token = rawi:s:{stall_id}:{step}:{sig}
step  = floor(unix_time / QR_STEP_SECONDS)
sig   = base64url(HMAC_SHA256(qr_secret, f"{stall_id}:{step}"))[:16]

verify_token accepts the current step and the previous one.

The QR image encodes scan_url(token), {APP_BASE_URL}/s/{token}: a phone camera opens it on the
website (stamp + follow). The future Liwa Passport app can read the token from the same URL."""

import base64
import hashlib
import hmac
import io
import secrets
import time
import uuid

import qrcode
from qrcode.constants import ERROR_CORRECT_M
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import Stall

PREFIX = "rawi:s"


def new_secret() -> bytes:
    return secrets.token_bytes(32)


def current_step(now: float | None = None) -> int:
    return int((time.time() if now is None else now) // get_settings().qr_step_seconds)


def _sig(secret: bytes, stall_id: uuid.UUID, step: int) -> str:
    mac = hmac.new(secret, f"{stall_id}:{step}".encode(), hashlib.sha256).digest()
    return base64.urlsafe_b64encode(mac).decode()[:16]


def generate_token(stall: Stall, now: float | None = None) -> tuple[str, int]:
    """Returns (token, seconds until the step changes)."""
    step_seconds = get_settings().qr_step_seconds
    t = time.time() if now is None else now
    step = int(t // step_seconds)
    expires_in = max(1, int(step_seconds - (t % step_seconds)))
    return f"{PREFIX}:{stall.id}:{step}:{_sig(stall.qr_secret, stall.id, step)}", expires_in


def parse_token(token: str) -> tuple[uuid.UUID, int, str] | None:
    parts = token.split(":") if isinstance(token, str) and len(token) < 200 else []
    if len(parts) != 5 or f"{parts[0]}:{parts[1]}" != PREFIX:
        return None
    try:
        return uuid.UUID(parts[2]), int(parts[3]), parts[4]
    except ValueError:
        return None


def verify_token(db: Session, token: str, now: float | None = None) -> Stall | None:
    """The stall if the token is valid for the current or previous step, else None."""
    parsed = parse_token(token)
    if parsed is None:
        return None
    stall_id, step, sig = parsed
    now_step = current_step(now)
    if step not in (now_step, now_step - 1):
        return None
    stall = db.get(Stall, stall_id)
    if stall is None or not stall.is_active:
        return None
    if not hmac.compare_digest(_sig(stall.qr_secret, stall.id, step), sig):
        return None
    return stall


def scan_url(token: str) -> str:
    return f"{get_settings().app_base_url}/s/{token}"


def png_data_url(token: str) -> str:
    qr = qrcode.QRCode(error_correction=ERROR_CORRECT_M, box_size=10, border=2)
    qr.add_data(token)
    qr.make(fit=True)
    buf = io.BytesIO()
    qr.make_image().save(buf)
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()
