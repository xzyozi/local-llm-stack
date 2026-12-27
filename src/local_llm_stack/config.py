"""Typed configuration models and loader aligned with LLS-DS-001."""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
import re
from typing import Any, Mapping

from local_llm_stack.errors import ConfigurationError

_ALLOWED_TIERS = frozenset({"tier1", "tier2", "tier3"})
_ALLOWED_BACKENDS = frozenset({"llama_cpp", "mlx", "mock"})
_ALLOWED_BIND_HOSTS = frozenset({"127.0.0.1", "::1"})
_ALLOWED_KV_QUANTS = frozenset({"q8_0", "q4_0", "f16"})
_ALLOWED_BACKEND_FORMATS = frozenset({"gguf", "mlx_safetensors"})
_PROFILE_ID_RE = re.compile(r"^[A-Za-z0-9_-]+$")
_ENV_NAME_RE = re.compile(r"^[A-Z][A-Z0-9_]*$")
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_SCHEMA_VER_RE = re.compile(r"^\d+\.\d+$")


def _require_str(data: Mapping[str, Any], key: str) -> str:
    value = data.get(key)
    if not isinstance(value, str) or not value:
        raise ConfigurationError(f"Field '{key}' must be a non-empty string.", param=key)
    return value


def _require_int(data: Mapping[str, Any], key: str, default: int | None = None) -> int:
    if key not in data and default is not None:
        return default
    value = data.get(key)
    if isinstance(value, bool) or not isinstance(value, int):
        raise ConfigurationError(f"Field '{key}' must be an integer.", param=key)
    return value


def _require_bool(data: Mapping[str, Any], key: str, default: bool) -> bool:
    if key not in data:
        return default
    value = data.get(key)
    if not isinstance(value, bool):
        raise ConfigurationError(f"Field '{key}' must be a boolean.", param=key)
    return value


@dataclass(frozen=True)
class ModelEntry:
    """Metadata for a locally stored model weight file (no weight bytes in Git)."""

    model_id: str
    backend_format: str
    source_url: str
    revision: str
    sha256: str
    license: str
    local_path: str
    weight_mb: int
    max_context_tokens: int = 4096

    def __post_init__(self) -> None:
        if not self.model_id or not _PROFILE_ID_RE.match(self.model_id):
            raise ConfigurationError("Field 'model_id' must match ^[A-Za-z0-9_-]+$.", param="model_id")
        if self.backend_format not in _ALLOWED_BACKEND_FORMATS:
            raise ConfigurationError(
                f"Field 'backend_format' must be one of {sorted(_ALLOWED_BACKEND_FORMATS)}.",
                param="backend_format",
            )
        if not _SHA256_RE.match(self.sha256):
            raise ConfigurationError("Field 'sha256' must be 64 lowercase hex characters.", param="sha256")
        if self.local_path.startswith("/") or ".." in Path(self.local_path).parts:
            raise ConfigurationError(
                "Field 'local_path' must be a relative path inside models/ without '..'.",
                param="local_path",
            )
        if self.weight_mb <= 0:
            raise ConfigurationError("Field 'weight_mb' must be > 0.", param="weight_mb")
        if self.max_context_tokens < 512:
            raise ConfigurationError("Field 'max_context_tokens' must be >= 512.", param="max_context_tokens")

    @classmethod
    def from_mapping(cls, data: Mapping[str, Any]) -> ModelEntry:
        return cls(
            model_id=_require_str(data, "model_id"),
            backend_format=str(data.get("backend_format", "gguf")),
            source_url=_require_str(data, "source_url"),
            revision=_require_str(data, "revision"),
            sha256=_require_str(data, "sha256"),
            license=_require_str(data, "license"),
            local_path=_require_str(data, "local_path"),
            weight_mb=_require_int(data, "weight_mb"),
            max_context_tokens=_require_int(data, "max_context_tokens", default=4096),
        )


@dataclass(frozen=True)
class RuntimeProfile:
    """Typed runtime configuration aligned with RUNTIME_PROFILE in LLS-DS-001."""

    profile_id: str
    total_memory_mb: int
    schema_version: str = "1.0"
    tier: str = "tier1"
    backend: str = "llama_cpp"
    bind_host: str = "127.0.0.1"
    bind_port: int = 8080
    reserved_memory_mb: int = 4096
    safety_margin_mb: int = 1024
    max_queue_depth: int = 8
    idle_ttl_sec: int = 300
    request_timeout_sec: int = 120
    kv_cache_quant_default: str = "q8_0"
    allow_kv_q4_0: bool = False
    log_content_opt_in: bool = False
    auth_token_env: str | None = None

    def __post_init__(self) -> None:
        if not _PROFILE_ID_RE.match(self.profile_id):
            raise ConfigurationError("Field 'profile_id' must match ^[A-Za-z0-9_-]+$.", param="profile_id")
        if not _SCHEMA_VER_RE.match(self.schema_version):
            raise ConfigurationError("Field 'schema_version' must match MAJOR.MINOR.", param="schema_version")
        if self.tier not in _ALLOWED_TIERS:
            raise ConfigurationError(f"Field 'tier' must be one of {sorted(_ALLOWED_TIERS)}.", param="tier")
        if self.backend not in _ALLOWED_BACKENDS:
            raise ConfigurationError(
                f"Field 'backend' must be one of {sorted(_ALLOWED_BACKENDS)}.",
                param="backend",
            )
        if self.bind_host not in _ALLOWED_BIND_HOSTS:
            raise ConfigurationError(
                "Field 'bind_host' must be loopback only ('127.0.0.1' or '::1').",
                param="bind_host",
            )
        if not (1024 <= self.bind_port <= 65535):
            raise ConfigurationError("Field 'bind_port' must be in range 1024..65535.", param="bind_port")
        if self.total_memory_mb <= 8192:
            raise ConfigurationError(
                "Field 'total_memory_mb' must be > 8192 (<= 8GB unsupported).",
                param="total_memory_mb",
            )
        if self.reserved_memory_mb < 0:
            raise ConfigurationError("Field 'reserved_memory_mb' must be >= 0.", param="reserved_memory_mb")
        if self.safety_margin_mb < 512:
            raise ConfigurationError("Field 'safety_margin_mb' must be >= 512.", param="safety_margin_mb")
        if self.max_queue_depth < 1:
            raise ConfigurationError("Field 'max_queue_depth' must be >= 1.", param="max_queue_depth")
        if self.idle_ttl_sec != 0 and self.idle_ttl_sec < 10:
            raise ConfigurationError("Field 'idle_ttl_sec' must be 0 (disabled) or >= 10.", param="idle_ttl_sec")
        if self.request_timeout_sec < 5:
            raise ConfigurationError("Field 'request_timeout_sec' must be >= 5.", param="request_timeout_sec")
        if self.kv_cache_quant_default not in _ALLOWED_KV_QUANTS:
            raise ConfigurationError(
                f"Field 'kv_cache_quant_default' must be one of {sorted(_ALLOWED_KV_QUANTS)}.",
                param="kv_cache_quant_default",
            )
        if self.kv_cache_quant_default == "q4_0" and not self.allow_kv_q4_0:
            raise ConfigurationError(
                "kv_cache_quant_default='q4_0' requires allow_kv_q4_0=true.",
                param="kv_cache_quant_default",
            )
        if self.auth_token_env is not None and not _ENV_NAME_RE.match(self.auth_token_env):
            raise ConfigurationError(
                "Field 'auth_token_env' must be an env var name (e.g. LLS_API_TOKEN), not a literal secret.",
                param="auth_token_env",
            )

    @property
    def available_memory_budget_mb(self) -> int:
        """Compute memory budget available for model weights and KV cache."""
        return self.total_memory_mb - self.reserved_memory_mb - self.safety_margin_mb

    @classmethod
    def from_mapping(cls, data: Mapping[str, Any]) -> RuntimeProfile:
        auth_token_env_raw = data.get("auth_token_env")
        if auth_token_env_raw is not None and not isinstance(auth_token_env_raw, str):
            raise ConfigurationError("Field 'auth_token_env' must be a string or null.", param="auth_token_env")

        return cls(
            profile_id=_require_str(data, "profile_id"),
            total_memory_mb=_require_int(data, "total_memory_mb"),
            schema_version=str(data.get("schema_version", "1.0")),
            tier=str(data.get("tier", "tier1")),
            backend=str(data.get("backend", "llama_cpp")),
            bind_host=str(data.get("bind_host", "127.0.0.1")),
            bind_port=_require_int(data, "bind_port", default=8080),
            reserved_memory_mb=_require_int(data, "reserved_memory_mb", default=4096),
            safety_margin_mb=_require_int(data, "safety_margin_mb", default=1024),
            max_queue_depth=_require_int(data, "max_queue_depth", default=8),
            idle_ttl_sec=_require_int(data, "idle_ttl_sec", default=300),
            request_timeout_sec=_require_int(data, "request_timeout_sec", default=120),
            kv_cache_quant_default=str(data.get("kv_cache_quant_default", "q8_0")),
            allow_kv_q4_0=_require_bool(data, "allow_kv_q4_0", default=False),
            log_content_opt_in=_require_bool(data, "log_content_opt_in", default=False),
            auth_token_env=auth_token_env_raw,
        )


def load_runtime_profile(path: Path) -> RuntimeProfile:
    """Load and validate a RuntimeProfile from JSON (or TOML on Python 3.11+)."""
    suffix = path.suffix.lower()
    raw_text = path.read_text(encoding="utf-8")
    if suffix == ".json":
        parsed = json.loads(raw_text)
    elif suffix == ".toml":
        try:
            import tomllib
        except ImportError as exc:
            raise ConfigurationError("TOML profiles require Python 3.11+ (use JSON on Python 3.10).") from exc
        parsed = tomllib.loads(raw_text)
    else:
        raise ConfigurationError(f"Unsupported profile extension: '{suffix}'. Use .json or .toml.")

    if not isinstance(parsed, Mapping):
        raise ConfigurationError("Profile root must be an object/table.")
    return RuntimeProfile.from_mapping(parsed)
