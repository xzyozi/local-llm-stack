"""Layer 3 adapter contracts and CI mock implementation."""

from local_llm_stack.adapters.base import (
    CapabilitySet,
    ChatMessage,
    EngineAdapter,
    GenerationRequest,
    GenerationResult,
)
from local_llm_stack.adapters.mock import MockAdapter

__all__ = [
    "CapabilitySet",
    "ChatMessage",
    "EngineAdapter",
    "GenerationRequest",
    "GenerationResult",
    "MockAdapter",
]
