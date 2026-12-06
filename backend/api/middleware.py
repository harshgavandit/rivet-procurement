import logging

import psycopg
from fastapi import HTTPException
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from backend.ai.client import AIError


LOG = logging.getLogger("rivet.api")
MAX_BODY = 3 * 1024 * 1024


class UploadLimit:
    def __init__(self, application):
        self.application = application

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.application(scope, receive, send)
        size = 0
        headers = dict(scope["headers"])
        content_length = headers.get(b"content-length", b"0")
        if content_length.isdigit() and int(content_length) > MAX_BODY:
            response = JSONResponse({"detail": "Request body is too large"}, status_code=413)
            return await response(scope, receive, send)

        async def limited_receive():
            nonlocal size
            message = await receive()
            size += len(message.get("body", b""))
            if size > MAX_BODY:
                raise HTTPException(413, "Request body is too large")
            return message

        await self.application(scope, limited_receive, send)


async def security_headers(request, call_next):
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["X-Frame-Options"] = "DENY"
    return response


async def validation_error(request, exc):
    del request
    return JSONResponse(status_code=422, content={"detail": [
        {"loc": error["loc"], "msg": error["msg"], "type": error["type"]} for error in exc.errors()
    ]})


async def conflict(request, exc):
    del request, exc
    return JSONResponse(status_code=409, content={"detail": "This record already exists or conflicts with current data"})


async def database_error(request, exc):
    del request, exc
    LOG.warning("database operation failed")
    return JSONResponse(status_code=503, content={"detail": "The database is temporarily unavailable"})


async def ai_error(request, exc):
    del request
    status = 503 if exc.retry else 502
    return JSONResponse(status_code=status, content={
        "detail": "The AI provider could not complete this operation. Please retry or check the workflow.",
        "code": exc.code,
    }, headers={"Retry-After": "10"} if exc.retry else None)


def configure_middleware(app):
    app.add_middleware(UploadLimit)
    app.middleware("http")(security_headers)
    app.add_exception_handler(RequestValidationError, validation_error)
    app.add_exception_handler(psycopg.IntegrityError, conflict)
    app.add_exception_handler(psycopg.Error, database_error)
    app.add_exception_handler(AIError, ai_error)
