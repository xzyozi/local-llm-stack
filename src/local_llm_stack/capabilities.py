"""Capability matrix validation and adapter registry (C-004 / ADR-007)."""

from __future__ import annotations

from collections.abc import Callable

from local_llm_stack.adapters.base import CapabilitySet, EngineAdapter, GenerationRequest
from local_llm_stack.errors import ConfigurationError, UnsupportedCapabilityError

_ALLOWED_KV_QUANTS = frozenset({"q8_0", "q4_0", "f16"})


def require_optional_capability(
    capabilities: CapabilitySet,
    capability_name: str,
    *,
    param: str | None = None,
) -> None:
    """Fail fast when a requested optional capability is not supported."""
    supported = getattr(capabilities, capability_name, None)
    if supported is not True:
        raise UnsupportedCapabilityError(
            f"Requested capability '{capability_name}' is not supported by active backend '{capabilities.backend}'.",
            param=param or capability_name,
        )


def validate_request_capabilities(
    request: GenerationRequest,
    capabilities: CapabilitySet,
    *,
    allow_kv_q4_0: bool = False,
) -> None:
    """Validate that the active backend supports every feature required by request."""
    if request.json_schema is not None:
        require_optional_capability(capabilities, "json_schema", param="response_format")

    if request.cache_prefix:
        require_optional_capability(capabilities, "prefix_caching", param="cache_prefix")

    if request.kv_cache_quant is not None:
        if request.kv_cache_quant not in _ALLOWED_KV_QUANTS:
            raise ConfigurationError(
                f"Unsupported kv_cache_quant value '{request.kv_cache_quant}'. "
                f"Expected one of {sorted(_ALLOWED_KV_QUANTS)}.",
                param="kv_cache_quant",
            )
        if request.kv_cache_quant == "q8_0":
            require_optional_capability(capabilities, "kv_cache_q8_0", param="kv_cache_quant")
        elif request.kv_cache_quant == "q4_0":
            if not allow_kv_q4_0:
                raise UnsupportedCapabilityError(
                    "kv_cache_quant='q4_0' is disabled by runtime profile (allow_kv_q4_0=false).",
                    param="kv_cache_quant",
                    http_status=400,
                )
            require_optional_capability(capabilities, "kv_cache_q4_0", param="kv_cache_quant")


class AdapterRegistry:
    """Registry that selects a Layer 2 adapter implementation by backend name."""

    def __init__(self) -> None:
        self._factories: dict[str, Callable[[], EngineAdapter]] = {}

    def register(self, backend: str, factory: Callable[[], EngineAdapter]) -> None:
        if not backend:
            raise ConfigurationError("Backend name must be non-empty.", param="backend")
        self._factories[backend] = factory

    def available_backends(self) -> tuple[str, ...]:
        return tuple(sorted(self._factories.keys()))

    def create(self, backend: str) -> EngineAdapter:
        factory = self._factories.get(backend)
        if factory is None:
            raise ConfigurationError(
                f"Backend '{backend}' is not registered. Available: {list(self.available_backends())}.",
                param="backend",
            )
        return factory()
