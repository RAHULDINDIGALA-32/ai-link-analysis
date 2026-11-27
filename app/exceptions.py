class AppError(Exception):
    code = "INTERNAL_ERROR"
    status_code = 500

    def __init__(self, message: str, details: object | None = None):
        super().__init__(message)
        self.message = message
        self.details = details


class InvalidURL(AppError):
    code, status_code = "INVALID_URL", 400


class BlockedURL(AppError):
    code, status_code = "BLOCKED_URL", 400


class WebsiteUnreachable(AppError):
    code, status_code = "WEBSITE_UNREACHABLE", 502


class UnsupportedContent(AppError):
    code, status_code = "UNSUPPORTED_CONTENT", 415


class InsufficientContent(AppError):
    code, status_code = "INSUFFICIENT_CONTENT", 422


class LLMError(AppError):
    code, status_code = "LLM_ERROR", 502


class LLMInvalidOutput(AppError):
    code, status_code = "LLM_INVALID_OUTPUT", 502


class RateLimited(AppError):
    code, status_code = "RATE_LIMITED", 429
