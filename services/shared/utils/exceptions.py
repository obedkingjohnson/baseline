"""Shared exception classes for all Baseline microservices."""


class SHException(Exception):
    """Base exception for Baseline."""
    def __init__(self, message: str = "An error occurred", status_code: int = 500):
        self.message = message
        self.status_code = status_code
        super().__init__(self.message)


class AuthenticationError(SHException):
    def __init__(self, message: str = "Authentication failed"):
        super().__init__(message, status_code=401)


class AuthorizationError(SHException):
    def __init__(self, message: str = "Insufficient permissions"):
        super().__init__(message, status_code=403)


class ResourceNotFoundError(SHException):
    def __init__(self, message: str | None = None, *, resource: str | None = None,
                 identifier: object = None):
        if message is None:
            message = f"{resource} not found" if resource else "Resource not found"
        super().__init__(message, status_code=404)


class ResourceConflictError(SHException):
    def __init__(self, message: str = "Resource already exists"):
        super().__init__(message, status_code=409)


class ValidationError(SHException):
    def __init__(self, message: str = "Validation failed"):
        super().__init__(message, status_code=422)


class TenantIsolationError(SHException):
    def __init__(self, message: str = "Cross-tenant access denied"):
        super().__init__(message, status_code=403)


class RateLimitExceededError(SHException):
    def __init__(self, message: str = "Rate limit exceeded"):
        super().__init__(message, status_code=429)


class ServiceError(SHException):
    def __init__(self, message: str = "Service error"):
        super().__init__(message, status_code=503)


class ConfigurationError(SHException):
    def __init__(self, message: str = "Configuration error"):
        super().__init__(message, status_code=500)


class ExternalServiceError(SHException):
    def __init__(self, message: str = "External service error", *, service: str | None = None,
                 **_ignored):
        if service and message == "External service error":
            message = f"{service} is unavailable"
        super().__init__(message, status_code=502)


class StorageError(SHException):
    def __init__(self, message: str = "Storage error"):
        super().__init__(message, status_code=500)



NotFoundError = ResourceNotFoundError
PermissionDeniedError = AuthorizationError
ConflictError = ResourceConflictError



def install_exception_handlers(app) -> None:
    """Map every SHException to its HTTP status with a JSON ``detail``.

    Without this, service-layer errors such as ``NotFoundError`` surfaced
    as HTTP 500 instead of 404/403/409/422.
    """
    from fastapi.responses import JSONResponse

    async def _handle(request, exc: SHException):
        return JSONResponse(status_code=exc.status_code, content={"detail": exc.message})

    app.add_exception_handler(SHException, _handle)
