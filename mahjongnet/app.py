"""The web application."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from urllib.parse import quote, urlsplit

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.exc import IntegrityError
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.sessions import SessionMiddleware

from . import __version__, admin, theme
from .accounts import instance_keys, use_https
from .ap import wants_activitypub
from .ap.routes import router as ap_router
from .ap.worker import worker
from .chores import chores
from .config import settings
from .db import SessionLocal, init_db
from .errors import NotAllowed, ServiceError
from .lang import tr
from .web.api_routes import router as api_router
from .web.admin_routes import router as admin_router
from .web.casual_routes import router as casual_router
from .web.deps import HERE, Language, LoginRequired, current_user, render, safe_path
from .web.club_routes import router as club_router
from .web.day_routes import router as day_router
from .web.elsewhere_routes import router as elsewhere_router
from .web.following_routes import router as following_router
from .web.guest_routes import router as guest_router
from .web.message_routes import router as message_router
from .web.play_routes import router as play_router
from .web.push_routes import router as push_router
from .web.routes import router as web_router
from .web.talk_routes import router as talk_router
from .web.tools_routes import router as tools_router
from .web.venue_routes import router as venue_router

log = logging.getLogger("uvicorn.error")
HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "same-origin",
    "Content-Security-Policy": "default-src 'none'; img-src 'self' data:; style-src 'self'; script-src 'self'; connect-src 'self'; manifest-src 'self'; form-action 'self'; base-uri 'none'; "
                               "frame-ancestors 'none'",
}

API_HEADERS = {"Access-Control-Allow-Origin": "*", "Access-Control-Allow-Methods": "GET, POST, PUT, DELETE", "Access-Control-Allow-Headers": "Authorization, Content-Type, If-None-Match, X-Scorer-Key",
               "Access-Control-Expose-Headers": "ETag, Retry-After", "Access-Control-Max-Age": "86400"}


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    with SessionLocal() as db:
        instance_keys(db)
        use_https(db)
        admin.load(db)
    worker.start()
    chores.start()
    yield
    chores.stop()
    worker.stop()


def _error(request: Request, message: str, status: int, headers: dict | None = None):
    if request.url.path.startswith("/api/"):
        return JSONResponse({"error": message}, status_code=status, headers=headers)
    if wants_activitypub(request.headers.get("accept")) or "x-mahjongnet" in request.headers or request.url.path.startswith(("/.well-known", "/nodeinfo", "/ap/", "/inbox")):
        return JSONResponse({"error": message}, status_code=status)
    with SessionLocal() as db:
        return render(request, "error.html", current_user(request, db), status=status, message=message)


def _offer_powers(request: Request, exc: NotAllowed):
    """For an admin who isn't using their powers: they only have to confirm it. None for everyone else."""
    with SessionLocal() as db:
        user = current_user(request, db)
        if user is None or not user.is_admin or user.powers:
            return None
        if "x-mahjongnet" in request.headers:
            return JSONResponse({"error": tr("Your admin powers are off. Turn them on to change this game.")}, status_code=exc.status)
        sent = request.method != "GET"
        back = urlsplit(request.headers.get("referer", "")).path if sent else request.url.path
        return render(request, "admin.html", user, status=exc.status, message=exc.message, sent=sent, next=safe_path(back))


def create_app() -> FastAPI:
    settings.make_secret()
    app = FastAPI(title="mahjongnet", version=__version__, lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(Language)                                     # inside the next one, whose session it reads
    app.add_middleware(SessionMiddleware, secret_key=settings.secret, session_cookie="mahjongnet_session", same_site="lax",
                       https_only=settings.secure_cookies, max_age=90 * 86400)

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        api = request.url.path.startswith("/api/")
        response = Response(status_code=204) if api and request.method == "OPTIONS" else await call_next(request)
        if api:                                                      # it doesn't look at cookies, so any site may use it
            response.headers.update(API_HEADERS)
            if "set-cookie" in response.headers:
                del response.headers["set-cookie"]
        if settings.map_tiles and request.url.path.startswith("/venues"):     # the only pages with maps
            response.headers["Content-Security-Policy"] = HEADERS["Content-Security-Policy"].replace("img-src 'self'", f"img-src 'self' https://{urlsplit(settings.map_tiles).netloc}")
        for name, value in HEADERS.items():
            response.headers.setdefault(name, value)
        if "x-live" in request.headers and "set-cookie" in response.headers:
            del response.headers["set-cookie"]                       # a page updating itself mustn't undo what a form just did
        return response

    @app.get("/static/color/{color}.css")
    def color_css(color: str):
        """Its address changes when theme.py does. Before the folder below, which would answer for it."""
        if not (color := theme.clean_color(f"#{color}")):
            raise HTTPException(404)
        return Response(theme.css(color), media_type="text/css", headers={"Cache-Control": "public, max-age=31536000, immutable"})

    app.mount("/static", StaticFiles(directory=str(HERE / "static")), name="static")
    app.include_router(ap_router)
    app.include_router(admin_router)
    app.include_router(api_router)
    app.include_router(web_router)
    app.include_router(play_router)
    app.include_router(day_router)
    app.include_router(venue_router)
    app.include_router(club_router)
    app.include_router(guest_router)                                 # before /play/{code}
    app.include_router(casual_router)
    app.include_router(message_router)
    app.include_router(following_router)
    app.include_router(talk_router)
    app.include_router(tools_router)
    app.include_router(push_router)
    app.include_router(elsewhere_router)

    @app.exception_handler(LoginRequired)
    async def login_required(request: Request, exc: LoginRequired):
        back = request.url.path if request.method == "GET" else "/"
        return RedirectResponse(f"/login?next={quote(back, safe='')}", status_code=303)

    @app.exception_handler(ServiceError)
    async def service_error(request: Request, exc: ServiceError):
        return isinstance(exc, NotAllowed) and not request.url.path.startswith("/api/") and _offer_powers(request, exc) or _error(request, exc.message, exc.status)

    @app.exception_handler(IntegrityError)
    async def changed_at_once(request: Request, exc: IntegrityError):
        log.warning("Two changes at once: %s", exc.orig)
        return _error(request, tr("Somebody else changed this at the same moment. Look at it again first."), 409)

    @app.exception_handler(RequestValidationError)
    async def bad_request(request: Request, exc: RequestValidationError):
        if request.url.path.startswith("/api/"):
            return JSONResponse({"error": tr("That can't be done."), "details": [{"where": [str(part) for part in e["loc"]], "what": e["msg"]} for e in exc.errors()]}, status_code=400)
        return _error(request, tr("That can't be done."), 400)

    @app.exception_handler(StarletteHTTPException)
    async def http_error(request: Request, exc: StarletteHTTPException):
        message = {404: tr("There's nothing at this address."), 405: tr("This address can't be opened like that.")}
        for_people = exc.detail in ("Not Found", "Method Not Allowed")
        return _error(request, message[exc.status_code] if for_people else exc.detail, exc.status_code, exc.headers)

    return app


app = create_app()
