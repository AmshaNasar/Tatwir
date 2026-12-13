import asyncio
import contextlib
import logging
from contextlib import asynccontextmanager
from decimal import Decimal
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.encoders import ENCODERS_BY_TYPE
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from sqlalchemy.exc import DataError, IntegrityError
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.config import get_settings
from app.db import SessionLocal
from app.errors import ApiError
from app.i18n import pick_lang, translate

log = logging.getLogger("rawi")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

# Money, hours and ratios are exact decimal strings in every response (as pydantic models already
# serialise them), never binary floats, including endpoints that return plain dicts.
ENCODERS_BY_TYPE[Decimal] = str

WEB_DIR = Path(__file__).resolve().parent.parent / "web"


async def _outbox_loop() -> None:
    from app.services.notifications import process_outbox

    def run_once() -> None:
        db = SessionLocal()
        try:
            process_outbox(db)
        finally:
            db.close()

    while True:
        try:
            await asyncio.to_thread(run_once)
        except Exception:  # keep the worker alive; log and retry
            log.exception("outbox worker error")
        await asyncio.sleep(get_settings().outbox_poll_seconds)


@asynccontextmanager
async def lifespan(app: FastAPI):
    task = asyncio.create_task(_outbox_loop()) if get_settings().outbox_worker_enabled else None
    yield
    if task:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task


app = FastAPI(title="Rawi API", version="1.0.0", lifespan=lifespan)


# ------------------------------------------------------------------ errors

def _lang(request: Request) -> str:
    return pick_lang(
        request.headers.get("accept-language"),
        getattr(request.state, "lang", None),
        get_settings().default_lang,
    )


def _envelope(request: Request, http_status: int, code: str, details=None, headers=None,
              params: dict | None = None) -> JSONResponse:
    body: dict = {"error": {"code": code, "message": translate(code, _lang(request), **(params or {}))}}
    if details is not None:
        body["error"]["details"] = details
    return JSONResponse(status_code=http_status, content=body, headers=headers)


@app.exception_handler(ApiError)
async def api_error_handler(request: Request, exc: ApiError):
    headers = {"Retry-After": str(exc.params["retry_after"])} if "retry_after" in exc.params else None
    return _envelope(request, exc.status_code, exc.code, exc.details, headers, exc.params)


@app.exception_handler(RequestValidationError)
async def validation_error_handler(request: Request, exc: RequestValidationError):
    details = [
        {"loc": [str(p) for p in e.get("loc", ())], "msg": e.get("msg", ""), "type": e.get("type", "")}
        for e in exc.errors()
    ]
    return _envelope(request, 422, "VALIDATION_ERROR", details)


_HTTP_CODES = {401: "NOT_AUTHENTICATED", 403: "FORBIDDEN", 404: "NOT_FOUND", 405: "METHOD_NOT_ALLOWED"}


@app.exception_handler(StarletteHTTPException)
async def http_error_handler(request: Request, exc: StarletteHTTPException):
    return _envelope(request, exc.status_code, _HTTP_CODES.get(exc.status_code, "HTTP_ERROR"),
                     params={"what": "resource"})


@app.exception_handler(IntegrityError)
async def integrity_error_handler(request: Request, exc: IntegrityError):
    # A database constraint caught something validation didn't (e.g. a race on a unique key).
    log.warning("integrity error on %s %s: %s", request.method, request.url.path, exc.orig)
    return _envelope(request, 409, "CONFLICT")


@app.exception_handler(DataError)
async def data_error_handler(request: Request, exc: DataError):
    log.warning("data error on %s %s: %s", request.method, request.url.path, exc.orig)
    return _envelope(request, 422, "VALIDATION_ERROR")


@app.exception_handler(Exception)
async def unhandled_error_handler(request: Request, exc: Exception):
    log.exception("unhandled error on %s %s", request.method, request.url.path)
    return _envelope(request, 500, "INTERNAL_ERROR")


# ------------------------------------------------------------------ security headers

CSP = (
    "default-src 'self'; img-src 'self' data: blob:; script-src 'self'; style-src 'self'; "
    "connect-src 'self'; font-src 'self'; object-src 'none'; base-uri 'none'; "
    "form-action 'self'; frame-ancestors 'none'"
)
# Swagger UI (/docs) and ReDoc (/redoc) load their assets from a CDN and boot with an inline script.
# They show no user data, so only those two pages get this looser policy.
DOCS_CSP = (
    "default-src 'self'; img-src 'self' data: https://fastapi.tiangolo.com https://cdn.jsdelivr.net; "
    "script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; "
    "style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net https://fonts.googleapis.com; "
    "font-src 'self' https://fonts.gstatic.com; connect-src 'self'; worker-src blob:; object-src 'none'; "
    "base-uri 'none'; frame-ancestors 'none'"
)
DOCS_PATHS = {"/docs", "/docs/oauth2-redirect", "/redoc"}
# The map page loads Leaflet (pinned with integrity hashes) and OpenStreetMap tiles. Nothing else gets this.
MAP_CSP = (
    "default-src 'self'; img-src 'self' data: https://tile.openstreetmap.org; script-src 'self' https://unpkg.com; "
    "style-src 'self' https://unpkg.com; connect-src 'self'; font-src 'self'; object-src 'none'; base-uri 'none'; "
    "form-action 'self'; frame-ancestors 'none'"
)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    h = response.headers
    path = request.url.path
    h.setdefault("Content-Security-Policy",
                 DOCS_CSP if path in DOCS_PATHS else MAP_CSP if path == "/map" else CSP)
    h.setdefault("X-Content-Type-Options", "nosniff")
    h.setdefault("X-Frame-Options", "DENY")
    # Consent links carry a token in the URL: never leak it via Referer.
    h.setdefault("Referrer-Policy", "no-referrer")
    h.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    h.setdefault("Cross-Origin-Opener-Policy", "same-origin")
    if get_settings().cookies_secure:
        h.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
    if request.url.path.startswith("/api/"):
        h.setdefault("Cache-Control", "no-store")
    return response


# ------------------------------------------------------------------ routes

@app.get("/health", tags=["meta"])
def health():
    db = SessionLocal()
    try:
        db.execute(text("SELECT 1"))
    finally:
        db.close()
    return {"status": "ok"}


def _include_routers() -> None:
    from app.routers import auth, files, public, shared
    from app.routers.business import router as business_router
    from app.routers.creator import router as creator_router
    from app.routers.organiser import router as organiser_router

    app.include_router(auth.router)
    app.include_router(shared.router)
    app.include_router(files.router)
    app.include_router(public.router)
    app.include_router(public.top_level)
    app.include_router(organiser_router)
    app.include_router(business_router)
    app.include_router(creator_router)


_include_routers()


def _page(name: str):
    def handler():
        return FileResponse(WEB_DIR / name, media_type="text/html")

    return handler


# Pretty URLs for the public pages; each page reads its id/token/code from the path.
app.add_api_route("/b/{business_id}", _page("b.html"), include_in_schema=False)
app.add_api_route("/producers", _page("producers.html"), include_in_schema=False)
app.add_api_route("/stories", _page("stories.html"), include_in_schema=False)
app.add_api_route("/youth", _page("youth.html"), include_in_schema=False)
app.add_api_route("/calendar", _page("calendar.html"), include_in_schema=False)
app.add_api_route("/map", _page("map.html"), include_in_schema=False)
app.add_api_route("/plan", _page("plan.html"), include_in_schema=False)
app.add_api_route("/consent/{token}", _page("consent.html"), include_in_schema=False)
app.add_api_route("/verify/{code}", _page("verify.html"), include_in_schema=False)

if WEB_DIR.exists():
    app.mount("/", StaticFiles(directory=WEB_DIR, html=True), name="web")
