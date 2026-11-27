import logging
import uuid

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.config import get_settings
from app.exceptions import AppError
from app.schemas import ErrorDetail, ErrorResponse, LinkAnalysisRequest, SuccessResponse
from app.services.analysis_service import AnalysisService
from app.utils.rate_limit import SlidingWindowLimiter

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
logger = logging.getLogger(__name__)
app = FastAPI(title="AI Link Analysis API", version="1.0.0")
analysis_service = AnalysisService()
limiter = SlidingWindowLimiter(get_settings().rate_limit_per_minute)


def error_response(code: str, message: str, status: int, details: object | None = None) -> JSONResponse:
    return JSONResponse(status_code=status, content=ErrorResponse(error=ErrorDetail(code=code, message=message, details=details)).model_dump(mode="json"))


@app.exception_handler(AppError)
async def app_error_handler(_: Request, exc: AppError) -> JSONResponse:
    logger.warning("Application error code=%s message=%s", exc.code, exc.message)
    return error_response(exc.code, exc.message, exc.status_code, exc.details)


@app.exception_handler(RequestValidationError)
async def validation_error_handler(_: Request, exc: RequestValidationError) -> JSONResponse:
    return error_response("INVALID_URL", "Request must contain a valid URL", 400, exc.errors())


@app.exception_handler(Exception)
async def unhandled_error_handler(_: Request, exc: Exception) -> JSONResponse:
    logger.exception("Unhandled request failure: %s", type(exc).__name__)
    return error_response("INTERNAL_ERROR", "An unexpected error occurred", 500)


@app.middleware("http")
async def rate_limit_link_analysis(request: Request, call_next):
    if request.url.path.rstrip("/") == "/link-analysis" and request.method == "POST":
        client_host = request.client.host if request.client else "unknown"
        if not limiter.allow(client_host):
            return error_response(
                "RATE_LIMITED",
                "Too many analysis requests from this address. Retry shortly.",
                429,
            )
    return await call_next(request)


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/", include_in_schema=False)
async def root() -> dict[str, object]:
    return {
        "message": "Welcome to the AI Link Analysis API",
        "docs": "/docs",
        "health": "/health",
        "analysis": {"method": "POST", "path": "/link-analysis"},
    }


@app.post("/link-analysis", response_model=SuccessResponse)
async def link_analysis(payload: LinkAnalysisRequest, request: Request) -> SuccessResponse:
    request_id = request.headers.get("X-Request-ID", str(uuid.uuid4()))
    logger.info("link-analysis request_id=%s", request_id)
    bypass_cache = request.headers.get("Cache-Control", "").lower() == "no-cache"
    return await analysis_service.analyze(payload.url, bypass_cache=bypass_cache)
