"""Deterministic mock engine adapter for CI and contract tests."""

from __future__ import annotations

import json

from local_llm_stack.adapters.base import (
    CapabilitySet,
    EngineAdapter,
    GenerationRequest,
    GenerationResult,
)


class MockAdapter(EngineAdapter):
    """In-memory adapter requiring no GPU, weights, or external binaries."""

    def __init__(
        self,
        *,
        capability_set: CapabilitySet | None = None,
        canned_response: str = "mock-response",
    ) -> None:
        self._capabilities = capability_set or CapabilitySet(
            backend="mock",
            json_schema=True,
            prefix_caching=True,
            kv_cache_q8_0=True,
            kv_cache_q4_0=False,
            embeddings=False,
            lora_hot_swap=False,
            streaming=False,
        )
        self._canned_response = canned_response
        self._loaded_model: str | None = None
        self._seen_prefixes: set[str] = set()
        self.call_count = 0

    def capabilities(self) -> CapabilitySet:
        return self._capabilities

    def is_loaded(self) -> bool:
        return self._loaded_model is not None

    def load(self, model_id: str) -> None:
        self._loaded_model = model_id

    def unload(self) -> None:
        self._loaded_model = None

    def generate(self, request: GenerationRequest) -> GenerationResult:
        if self._loaded_model != request.model:
            self.load(request.model)
        self.call_count += 1

        if request.json_schema is not None:
            content = json.dumps({"status": "ok"}, ensure_ascii=False)
            schema_valid: bool | None = True
        else:
            content = self._canned_response
            schema_valid = None

        prompt_tokens = sum(max(1, len(m.content.split())) for m in request.messages)
        completion_tokens = max(1, len(content.split()))
        cache_hit: bool | None = False
        if request.cache_prefix and self._capabilities.prefix_caching:
            prefix_key = request.messages[0].content if request.messages else ""
            if prefix_key in self._seen_prefixes:
                cache_hit = True
            else:
                self._seen_prefixes.add(prefix_key)
                cache_hit = False
        return GenerationResult(
            content=content,
            model=request.model,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            ttft_ms=5 if cache_hit else 20,
            decode_tok_s=100.0,
            prefix_cache_hit=cache_hit if self._capabilities.prefix_caching else None,
            schema_valid=schema_valid,
        )
