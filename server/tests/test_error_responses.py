"""Regression tests for browser-visible error responses.

A 500 raised inside Starlette's ServerErrorMiddleware bypasses CORSMiddleware.
Without explicit CORS headers the browser cannot read the response and reports
"Network Error" instead of the real status, which made upload failures
impossible to diagnose in production.
"""

import pytest
from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.testclient import TestClient

from app.core.config import settings
from app.core.exceptions import (
    AppError,
    app_error_handler,
    unhandled_exception_handler,
    validation_error_handler,
)

ORIGIN = "http://localhost:5173"


@pytest.fixture
def client() -> TestClient:
    app = FastAPI()
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.allowed_origins) + [ORIGIN],
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.add_exception_handler(AppError, app_error_handler)
    app.add_exception_handler(RequestValidationError, validation_error_handler)
    app.add_exception_handler(Exception, unhandled_exception_handler)

    @app.get("/boom")
    def boom():
        raise RuntimeError("kaboom")

    @app.get("/app-error")
    def app_error():
        raise AppError("nope", status_code=503, error_code="TEST_ERROR")

    return TestClient(app, raise_server_exceptions=False)


def test_unhandled_exception_is_a_readable_cors_json_response(client: TestClient):
    response = client.get("/boom", headers={"Origin": ORIGIN})

    assert response.status_code == 500
    assert response.headers["access-control-allow-origin"] == ORIGIN
    assert response.json()["error_code"] == "INTERNAL_SERVER_ERROR"


def test_app_error_keeps_cors_headers(client: TestClient):
    response = client.get("/app-error", headers={"Origin": ORIGIN})

    assert response.status_code == 503
    assert response.headers["access-control-allow-origin"] == ORIGIN
    assert response.json()["message"] == "nope"


def test_error_from_disallowed_origin_gets_no_allow_origin(client: TestClient):
    response = client.get("/boom", headers={"Origin": "https://evil.example"})

    assert response.status_code == 500
    assert "access-control-allow-origin" not in response.headers
