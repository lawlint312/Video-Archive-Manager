"""How much a request may send before anybody has looked at who sent it.

FastAPI reads the whole body first and runs `Depends(auth…)` afterwards, and
uvicorn has no limit of its own. So without signing in, a 300 MB login took
the server from 59 to 774 MB of memory, and a 300 MB upload was written to the
temp folder in full before the answer was 401 (measured 2026-12-25).

Three limits, by what the request can show for itself:

  * nothing               64 KB — a login, a two-factor code, the first setup
  * a valid session       64 MB — the largest JSON the pages send is a plan or
                          a list of paths, a few MB
  * …and the upload box   1 GB — several saved AVBase pages of ~17 MB at once;
                          Starlette keeps those on disk, not in memory

A plain ASGI middleware rather than `@app.middleware("http")`: it has to act
before the body is touched, and must add nothing to a video being streamed.
"""
from __future__ import annotations

import logging
from http.cookies import CookieError, SimpleCookie

from fastapi import HTTPException
from fastapi.responses import JSONResponse

from . import auth
from .config import SESSION_COOKIE

log = logging.getLogger("vam.security")

ANYONE = 64 << 10
SIGNED_IN = 64 << 20
UPLOAD = 1 << 30
UPLOAD_PATHS = {"/api/wiki/preview": "lookup"}      # path → permission it needs


def _size(n: int) -> str:
    return (f"{n >> 30} GB" if n >= 1 << 30 else
            f"{n >> 20} MB" if n >= 1 << 20 else f"{n >> 10} KB")


def _message(limit: int) -> str:
    return f"送出的內容太大（上限 {_size(limit)}）"


def _user(scope) -> dict | None:
    raw = b"; ".join(v for k, v in scope["headers"] if k == b"cookie").decode("latin-1")
    try:
        morsel = SimpleCookie(raw).get(SESSION_COOKIE)
    except CookieError:
        return None
    return auth.user_for_token(morsel.value) if morsel else None


def limit_for(scope) -> int:
    """Only asked when a body is over `ANYONE`: it reads the database."""
    user = _user(scope)
    if not user:
        return ANYONE
    perm = UPLOAD_PATHS.get(scope.get("path", ""))
    return UPLOAD if perm and perm in auth.perms_of(user) else SIGNED_IN


class BodyLimit:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        headers = dict(scope["headers"])
        length = headers.get(b"content-length", b"")
        if length.isdigit():
            # the server holds the client to what it declared
            n = int(length)
            if n > ANYONE:
                limit = limit_for(scope)
                if n > limit:
                    self._refused(scope, n, limit)
                    return await JSONResponse({"detail": _message(limit)},
                                              status_code=413)(scope, receive, send)
            return await self.app(scope, receive, send)
        if b"transfer-encoding" not in headers:
            return await self.app(scope, receive, send)

        # sent in pieces, with no size given: count them as they arrive
        got, limit, over, told = 0, None, False, False

        async def counted():
            nonlocal got, limit, over
            msg = await receive()
            got += len(msg.get("body") or b"")
            if got > ANYONE:
                if limit is None:
                    limit = limit_for(scope)
                if got > limit:
                    self._refused(scope, got, limit)
                    over = True
                    raise HTTPException(status_code=413, detail=_message(limit))
            return msg

        async def answered(msg):
            # FastAPI turns whatever stops it reading into its own 400
            nonlocal told
            if not over:
                return await send(msg)
            if not told:
                told = True
                await JSONResponse({"detail": _message(limit)},
                                   status_code=413)(scope, receive, send)
        await self.app(scope, counted, answered)

    @staticmethod
    def _refused(scope, n: int, limit: int):
        log.warning("refused %s %s: body of %s or more, limit %s",
                    scope.get("method"), scope.get("path"), _size(n), _size(limit))
