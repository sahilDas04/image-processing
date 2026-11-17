from typing import Any

from fastapi import Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.core.config import settings


class AppError(Exception):
    def __init__(
        self,
        message: str,
        *,
        status_code: int = status.HTTP_400_BAD_REQUEST,
        error_code: str = "APP_ERROR",
        details: dict[str, Any] | None = None,
    ) -> None:
        self.message = message
        self.status_code = status_code
        self.error_code = error_code
        self.details = details or {}


def _cors_headers(request: Request) -> dict[str, str]:
    """Return CORS headers for an error response.

    Starlette installs the ``Exception`` handler on the outermost
    ServerErrorMiddleware, which wraps CORSMiddleware. A 500 produced there
    never flows back through CORS middleware, so without these headers the
    browser reports an opaque "Network Error" instead of the real status and
    message. Every error handler adds them to keep failures debuggable.
    """
    origin = request.headers.get("origin")
    if not origin or origin not in settings.allowed_origins:
        return {}
    return {"Access-Control-Allow-Origin": origin, "Vary": "Origin"}


def error_response(
    *,
    status_code: int,
    message: str,
    error_code: str,
    details: dict[str, Any] | list[Any] | None = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={
            "success": False,
            "message": message,
            "error_code": error_code,
            "details": details or {},
        },
        headers=headers,
    )


async def app_error_handler(request: Request, exc: AppError) -> JSONResponse:
    return error_response(
        status_code=exc.status_code,
        message=exc.message,
        error_code=exc.error_code,
        details=exc.details,
        headers=_cors_headers(request),
    )


async def validation_error_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    return error_response(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        message="Request validation failed.",
        error_code="VALIDATION_ERROR",
        details=exc.errors(),
        headers=_cors_headers(request),
    )


async def unhandled_exception_handler(request: Request, _: Exception) -> JSONResponse:
    return error_response(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        message="An unexpected server error occurred.",
        error_code="INTERNAL_SERVER_ERROR",
        headers=_cors_headers(request),
    )
