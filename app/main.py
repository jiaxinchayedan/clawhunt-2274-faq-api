"""Read-only FAQ endpoints for the member mini app."""

from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.config import load_settings
from app.errors import ApiError, api_error_handler
from app.mini.faq.api import router as faq_router
from app.mini.faq.views import build_deduper

settings = load_settings()

app = FastAPI(title="Member Mini FAQ API", version="1.0.0")
app.add_exception_handler(ApiError, api_error_handler)


@app.exception_handler(RequestValidationError)
async def validation_error_handler(_: Request, exc: RequestValidationError) -> JSONResponse:
    fields = [".".join(str(part) for part in error.get("loc", ())) for error in exc.errors()]
    return JSONResponse(
        status_code=422,
        content={"error_code": "VALIDATION_ERROR", "message": "请求参数不合法", "fields": fields},
    )


app.state.settings = settings
app.state.view_deduper = build_deduper(settings)
app.include_router(faq_router)


@app.get("/healthz", include_in_schema=False)
def healthz() -> dict[str, str]:
    return {"status": "ok"}
