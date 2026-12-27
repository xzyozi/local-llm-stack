"""Abstract Layer 3 engine adapter contract."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any, Mapping, Sequence


@dataclass(frozen=True)
class CapabilitySet:
    """Declared core and optional capabilities for a backend adapter."""

    backend: str
    chat_completions: bool = True
    models: bool = True
    health: bool = True
    capabilities: bool = True
    json_schema: bool = False
    prefix_caching: bool = False
    kv_cache_q8_0: bool = False
    kv_cache_q4_0: bool = False
    embeddings: bool = False
    lora_hot_swap: bool = False
    streaming: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "backend": self.backend,
            "core": {
                "chat_completions": self.chat_completions,
                "models": self.models,
                "health": self.health,
                "capabilities": self.capabilities,
            },
            "optional": {
                "json_schema": self.json_schema,
                "prefix_caching": self.prefix_caching,
                "kv_cache_q8_0": self.kv_cache_q8_0,
                "kv_cache_q4_0": self.kv_cache_q4_0,
                "embeddings": self.embeddings,
                "lora_hot_swap": self.lora_hot_swap,
                "streaming": self.streaming,
            },
        }


@dataclass(frozen=True)
class ChatMessage:
    """Single message in a chat completion request."""

    role: str
    content: str


@dataclass(frozen=True)
class GenerationRequest:
    """Engine-agnostic generation request DTO."""

    model: str
    messages: Sequence[ChatMessage]
    max_tokens: int = 256
    temperature: float = 0.2
    json_schema: Mapping[str, Any] | None = None
    cache_prefix: bool = False
    kv_cache_quant: str | None = None


@dataclass(frozen=True)
class GenerationResult:
    """Engine-agnostic generation output and measured telemetry."""

    content: str
    model: str
    prompt_tokens: int
    completion_tokens: int
    ttft_ms: int
    decode_tok_s: float
    prefix_cache_hit: bool | None = None
    schema_valid: bool | None = None
    finish_reason: str = "stop"


class EngineAdapter(ABC):
    """Contract implemented by all Layer 2 engine adapters."""

    @abstractmethod
    def capabilities(self) -> CapabilitySet:
        """Return declared core and optional capabilities."""

    @abstractmethod
    def is_loaded(self) -> bool:
        """Return whether a model is currently loaded."""

    @abstractmethod
    def load(self, model_id: str) -> None:
        """Load the specified model into memory."""

    @abstractmethod
    def unload(self) -> None:
        """Unload the currently loaded model and release resources."""

    @abstractmethod
    def generate(self, request: GenerationRequest) -> GenerationResult:
        """Execute text generation according to the engine-agnostic request."""
