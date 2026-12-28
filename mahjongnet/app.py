"""The web application."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from urllib.parse import quote

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.exc import IntegrityError
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.sessions import SessionMiddleware

from . import __version__
from .accounts import instance_keys, use_https
from .ap import wants_activitypub
from .ap.routes import router as ap_router
from .config import settings
from .db import SessionLocal, init_db
from .errors import ServiceError
from .lang import tr
from .web.casual_routes import router as casual_router
from .web.deps import HERE, Language, LoginRequired, current_user, render
from .web.message_routes import router as message_router
from .web.play_routes import router as play_router
from .web.routes import router as web_router

log = logging.getLogger("uvicorn.error")
HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "same-origin",
    "Content-Security-Policy": "default-src 'none'; img-src 'self' data:; style-src 'self'; script-src 'self'; connect-src 'self'; manifest-src 'self'; form-action 'self'; base-uri 'none'; "
                               "frame-ancestors 'none'",
}


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    with SessionLocal() as db:
        instance_keys(db)
        use_https(db)
    yield


def _error(request: Request, message: str, status: int):
    if wants_activitypub(request.headers.get("accept")) or "x-mahjongnet" in request.headers or request.url.path.startswith(("/.well-known", "/nodeinfo", "/ap/", "/inbox")):
        return JSONResponse({"error": message}, status_code=status)
    with SessionLocal() as db:
        return render(request, "error.html", current_user(request, db), status=status, message=message)


def create_app() -> FastAPI:
    settings.make_secret()
    app = FastAPI(title="mahjongnet", version=__version__, lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(Language)                                     # inside the next one, whose session it reads
    app.add_middleware(SessionMiddleware, secret_key=settings.secret, session_cookie="mahjongnet_session", same_site="lax",
                       https_only=settings.secure_cookies, max_age=90 * 86400)

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        for name, value in HEADERS.items():
            response.headers.setdefault(name, value)
        if "x-live" in request.headers and "set-cookie" in response.headers:
            del response.headers["set-cookie"]                       # a page updating itself mustn't undo what a form just did
        return response

    app.mount("/static", StaticFiles(directory=str(HERE / "static")), name="static")
    app.include_router(ap_router)
    app.include_router(web_router)
    app.include_router(play_router)
    app.include_router(casual_router)
    app.include_router(message_router)

    @app.exception_handler(LoginRequired)
    async def login_required(request: Request, exc: LoginRequired):
        back = request.url.path if request.method == "GET" else "/"
        return RedirectResponse(f"/login?next={quote(back, safe='')}", status_code=303)

    @app.exception_handler(ServiceError)
    async def service_error(request: Request, exc: ServiceError):
        return _error(request, exc.message, exc.status)

    @app.exception_handler(IntegrityError)
    async def changed_at_once(request: Request, exc: IntegrityError):
        log.warning("Two changes at once: %s", exc.orig)
        return _error(request, tr("Somebody else changed this at the same moment. Look at it again first."), 409)

    @app.exception_handler(RequestValidationError)
    async def bad_request(request: Request, exc: RequestValidationError):
        return _error(request, tr("That can't be done."), 400)

    @app.exception_handler(StarletteHTTPException)
    async def http_error(request: Request, exc: StarletteHTTPException):
        message = {404: tr("There's nothing at this address."), 405: tr("This address can't be opened like that.")}
        for_people = exc.detail in ("Not Found", "Method Not Allowed")
        return _error(request, message[exc.status_code] if for_people else exc.detail, exc.status_code)

    return app


app = create_app()
