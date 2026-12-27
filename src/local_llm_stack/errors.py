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


class AuthenticationError(StackError):
    """Raised when Bearer token authentication fails."""

    def __init__(self, message: str = "Invalid or missing bearer token.") -> None:
        super().__init__(
            message,
            code="ERR-AUTH-001",
            error_type="authentication_error",
            http_status=401,
            retryable=False,
        )


class ForbiddenOriginError(StackError):
    """Raised when Host or Origin validation rejects a request."""

    def __init__(self, message: str) -> None:
        super().__init__(
            message,
            code="ERR-SEC-001",
            error_type="forbidden_origin",
            http_status=403,
            retryable=False,
        )


class ModelNotFoundError(StackError):
    """Raised when a requested model ID is not registered in the profile."""

    def __init__(self, model_id: str) -> None:
        super().__init__(
            f"Model '{model_id}' is not registered.",
            code="ERR-MOD-001",
            error_type="model_not_found",
            http_status=404,
            param="model",
            retryable=False,
        )


class NotImplementedFeatureError(StackError):
    """Raised for Phase 1 stub endpoints such as /v1/embeddings."""

    def __init__(self, message: str, *, code: str = "ERR-EMB-001") -> None:
        super().__init__(
            message,
            code=code,
            error_type="not_implemented",
            http_status=501,
            retryable=False,
        )


class QueueFullError(StackError):
    """Raised when the serialized inference queue reaches max_queue_depth."""

    def __init__(self, max_queue_depth: int) -> None:
        super().__init__(
            f"Inference queue is full (max_queue_depth={max_queue_depth}).",
            code="ERR-QUE-001",
            error_type="queue_full",
            http_status=429,
            retryable=True,
        )


class MemoryBudgetExceededError(StackError):
    """Raised when estimated memory exceeds the available runtime budget."""

    def __init__(self, estimated_mb: int, budget_mb: int) -> None:
        super().__init__(
            f"Estimated memory ({estimated_mb} MB) exceeds available budget ({budget_mb} MB).",
            code="ERR-MEM-001",
            error_type="memory_budget_exceeded",
            http_status=503,
            retryable=True,
        )


class GatewayTimeoutError(StackError):
    """Raised when queue wait or inference exceeds request_timeout_sec."""

    def __init__(self, timeout_sec: float) -> None:
        super().__init__(
            f"Request timed out after {timeout_sec:.1f}s.",
            code="ERR-TMO-001",
            error_type="timeout",
            http_status=504,
            retryable=True,
        )


class ClientDisconnectedError(StackError):
    """Raised when client disconnect cancels a queued or running request."""

    def __init__(self, message: str = "Client disconnected before completion.") -> None:
        super().__init__(
            message,
            code="ERR-CLI-001",
            error_type="client_disconnected",
            http_status=499,
            retryable=False,
        )
