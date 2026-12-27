"""Layer 3 adapter contracts and CI mock implementation."""

from local_llm_stack.adapters.base import (
    CapabilitySet,
    ChatMessage,
    EngineAdapter,
    GenerationRequest,
    GenerationResult,
)
from local_llm_stack.adapters.gbnf import json_schema_to_gbnf, validate_json_against_schema
from local_llm_stack.adapters.llama_cpp import LlamaCppAdapter, LlamaCppConfig, build_server_command
from local_llm_stack.adapters.mock import MockAdapter

__all__ = [
    "CapabilitySet",
    "ChatMessage",
    "EngineAdapter",
    "GenerationRequest",
    "GenerationResult",
    "LlamaCppAdapter",
    "LlamaCppConfig",
    "MockAdapter",
    "build_server_command",
    "json_schema_to_gbnf",
    "validate_json_against_schema",
]
