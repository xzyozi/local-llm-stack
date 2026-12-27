"""Structured error definitions aligned with LLS-IF-001."""

from __future__ import annotations


class StackError(Exception):
    """Base error carrying an IF/API error code and HTTP status mapping."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "ERR-INT-001",
        error_type: str = "internal_error",
        http_status: int = 500,
        param: str | None = None,
        retryable: bool = False,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.code = code
        self.error_type = error_type
        self.http_status = http_status
        self.param = param
        self.retryable = retryable


class ConfigurationError(StackError):
    """Raised when a typed runtime profile or model manifest is invalid."""

    def __init__(self, message: str, *, param: str | None = None) -> None:
        super().__init__(
            message,
            code="ERR-REQ-001",
            error_type="invalid_request_error",
            http_status=400,
            param=param,
            retryable=False,
        )


class UnsupportedCapabilityError(StackError):
    """Raised when an active backend does not support a requested capability."""

    def __init__(
        self,
        message: str,
        *,
        param: str | None = None,
        http_status: int = 501,
    ) -> None:
        super().__init__(
            message,
            code="ERR-CAP-001",
            error_type="unsupported_capability",
            http_status=http_status,
            param=param,
            retryable=False,
        )
