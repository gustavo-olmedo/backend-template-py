"""Error responses shaped like NestJS: {statusCode, message, error}."""

from http import HTTPStatus

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException


def _body(status_code: int, message: object) -> dict[str, object]:
    try:
        error = HTTPStatus(status_code).phrase
    except ValueError:
        error = "Error"
    return {"statusCode": status_code, "message": message, "error": error}


def _validation_messages(exc: RequestValidationError) -> list[str]:
    messages = []
    for err in exc.errors():
        # Skip the leading "body"/"query"/"path" segment of the location.
        field = ".".join(str(part) for part in err["loc"][1:])
        messages.append(f"{field}: {err['msg']}" if field else err["msg"])
    return messages


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(StarletteHTTPException)
    async def http_exception_handler(
        _request: Request, exc: StarletteHTTPException
    ) -> JSONResponse:
        return JSONResponse(
            _body(exc.status_code, exc.detail),
            status_code=exc.status_code,
            headers=getattr(exc, "headers", None),
        )

    # Validation errors are 400 (not FastAPI's default 422) like Nest's
    # ValidationPipe, which the frontend relies on.
    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(
        _request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        return JSONResponse(_body(400, _validation_messages(exc)), status_code=400)
