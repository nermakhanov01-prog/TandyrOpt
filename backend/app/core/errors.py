from __future__ import annotations

from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import DataError, IntegrityError

from app.domains.localization.catalog import translate


class AppError(Exception):
    def __init__(
        self,
        code: str,
        status_code: int = 400,
        detail: str | None = None,
        extra: dict[str, Any] | None = None,
    ) -> None:
        self.code = code
        self.status_code = status_code
        self.detail = detail
        self.extra = extra or {}
        super().__init__(detail or code)


def extract_locale(request: Request) -> str:
    query_locale = request.query_params.get("locale")
    if query_locale in ("ru", "kk"):
        return query_locale
    header = request.headers.get("accept-language", "").lower()
    if header.startswith("kk") or "kk" in header.split(",")[0]:
        return "kk"
    return "ru"


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def handle_app_error(request: Request, exc: AppError) -> JSONResponse:
        locale = extract_locale(request)
        localized_detail = exc.detail or translate(f"errors.{exc.code}", locale)
        body: dict[str, Any] = {
            "type": f"https://tandyropt.local/errors/{exc.code.lower()}",
            "title": exc.code,
            "status": exc.status_code,
            "detail": localized_detail,
            "code": exc.code,
            "request_id": getattr(request.state, "request_id", None),
        }
        if exc.extra:
            body["meta"] = exc.extra
        return JSONResponse(status_code=exc.status_code, content=body)

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        locale = extract_locale(request)
        sanitized_errors = []
        for err in exc.errors():
            sanitized_errors.append(
                {
                    "loc": list(err.get("loc", [])),
                    "msg": err.get("msg", "Invalid value"),
                    "type": err.get("type", "value_error"),
                }
            )
        return JSONResponse(
            status_code=422,
            content={
                "type": "https://tandyropt.local/errors/validation_error",
                "title": "VALIDATION_ERROR",
                "status": 422,
                "detail": translate("errors.VALIDATION_ERROR", locale),
                "code": "VALIDATION_ERROR",
                "errors": sanitized_errors,
                "request_id": getattr(request.state, "request_id", None),
            },
        )

    @app.exception_handler(IntegrityError)
    async def handle_integrity_error(request: Request, exc: IntegrityError) -> JSONResponse:
        return await handle_app_error(
            request, AppError("CONFLICT", status_code=409, detail="The request conflicts with existing data")
        )

    @app.exception_handler(DataError)
    async def handle_data_error(request: Request, exc: DataError) -> JSONResponse:
        return await handle_app_error(request, AppError("VALIDATION_ERROR", status_code=422))
