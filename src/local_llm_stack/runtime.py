"""Runtime guard, serialized queue, idle TTL unload, and cancellation (C-002 / C-003)."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
import math
import threading
import time
from typing import Any
import uuid

from local_llm_stack.adapters.base import (
    CapabilitySet,
    EngineAdapter,
    GenerationRequest,
    GenerationResult,
)
from local_llm_stack.capabilities import validate_request_capabilities
from local_llm_stack.config import ModelEntry, RuntimeProfile
from local_llm_stack.errors import (
    ClientDisconnectedError,
    GatewayTimeoutError,
    MemoryBudgetExceededError,
    ModelNotFoundError,
    QueueFullError,
    StackError,
)
from local_llm_stack.observer import JsonlMetricLogger, MetricEvent

_MIN_CONTEXT_TOKENS = 256


@dataclass(frozen=True)
class MemoryBudgetDecision:
    """Result of pre-flight memory budget evaluation."""

    effective_max_tokens: int
    estimated_mb: int
    budget_mb: int
    degraded_actions: tuple[str, ...] = ()


@dataclass(frozen=True)
class RuntimeResponse:
    """Completed generation result paired with gateway telemetry metadata."""

    request_id: str
    result: GenerationResult
    queue_wait_ms: int
    degraded_actions: tuple[str, ...]


def estimate_memory_mb(
    model_weight_mb: int,
    max_tokens: int,
    *,
    kv_mb_per_1k_tokens: int = 128,
) -> int:
    """Estimate memory footprint from model weights and KV cache allowance."""
    kv_mb = math.ceil((max(1, max_tokens) / 1000.0) * kv_mb_per_1k_tokens)
    return model_weight_mb + kv_mb


def evaluate_memory_budget(
    profile: RuntimeProfile,
    model_weight_mb: int,
    requested_max_tokens: int,
    *,
    kv_mb_per_1k_tokens: int = 128,
) -> MemoryBudgetDecision:
    """Enforce degradation order: shrink context first, then fail with HTTP 503."""
    budget_mb = profile.available_memory_budget_mb
    estimated = estimate_memory_mb(
        model_weight_mb,
        requested_max_tokens,
        kv_mb_per_1k_tokens=kv_mb_per_1k_tokens,
    )
    if estimated <= budget_mb:
        return MemoryBudgetDecision(
            effective_max_tokens=requested_max_tokens,
            estimated_mb=estimated,
            budget_mb=budget_mb,
        )

    remaining_for_kv = budget_mb - model_weight_mb
    if remaining_for_kv > 0:
        shrunk_tokens = int((remaining_for_kv / kv_mb_per_1k_tokens) * 1000)
        if shrunk_tokens >= _MIN_CONTEXT_TOKENS:
            effective = min(requested_max_tokens, shrunk_tokens)
            shrunk_est = estimate_memory_mb(
                model_weight_mb,
                effective,
                kv_mb_per_1k_tokens=kv_mb_per_1k_tokens,
            )
            if shrunk_est <= budget_mb:
                return MemoryBudgetDecision(
                    effective_max_tokens=effective,
                    estimated_mb=shrunk_est,
                    budget_mb=budget_mb,
                    degraded_actions=("context_shrunk",),
                )

    raise MemoryBudgetExceededError(estimated_mb=estimated, budget_mb=budget_mb)


class GatewayRuntime:
    """Coordinates serialized execution, budget guard, TTL unload, and metrics."""

    def __init__(
        self,
        *,
        profile: RuntimeProfile,
        adapter: EngineAdapter,
        observer: JsonlMetricLogger,
        models: Mapping[str, ModelEntry],
        clock: Callable[[], float] = time.monotonic,
        kv_mb_per_1k_tokens: int = 128,
    ) -> None:
        self.profile = profile
        self.adapter = adapter
        self.observer = observer
        self._models = dict(models)
        self._clock = clock
        self._kv_mb_per_1k_tokens = kv_mb_per_1k_tokens

        self._state_lock = threading.Lock()
        self._exec_lock = threading.Lock()
        self._pending_count = 0
        self._last_used_at: float | None = None

    @property
    def queue_depth(self) -> int:
        with self._state_lock:
            return self._pending_count

    def capabilities_payload(self) -> dict[str, Any]:
        caps: CapabilitySet = self.adapter.capabilities()
        payload = caps.to_dict()
        payload["tier"] = self.profile.tier
        return payload

    def models_payload(self) -> dict[str, Any]:
        loaded = self.adapter.is_loaded()
        data = []
        for entry in self._models.values():
            data.append(
                {
                    "id": entry.model_id,
                    "object": "model",
                    "created": 0,
                    "owned_by": "local-llm-stack",
                    "x_lls": {
                        "backend": self.adapter.capabilities().backend,
                        "format": entry.backend_format,
                        "loaded": loaded,
                        "context_limit": entry.max_context_tokens,
                        "weight_mb": entry.weight_mb,
                    },
                }
            )
        return {"object": "list", "data": data}

    def health_payload(self) -> dict[str, Any]:
        budget = self.profile.available_memory_budget_mb
        depth = self.queue_depth
        return {
            "status": "degraded" if depth >= self.profile.max_queue_depth else "ok",
            "backend": self.adapter.capabilities().backend,
            "model_loaded": self.adapter.is_loaded(),
            "queue_depth": depth,
            "memory_budget_mb": budget,
            "memory_available_mb": budget,
            "swap_mb": None,
        }

    def maybe_unload_idle(self) -> bool:
        """Unload model when idle time exceeds profile.idle_ttl_sec."""
        ttl = self.profile.idle_ttl_sec
        if ttl <= 0:
            return False
        if not self._exec_lock.acquire(blocking=False):
            return False
        try:
            with self._state_lock:
                last_used = self._last_used_at
            if last_used is None or not self.adapter.is_loaded():
                return False
            if (self._clock() - last_used) >= ttl:
                self.adapter.unload()
                with self._state_lock:
                    self._last_used_at = None
                return True
            return False
        finally:
            self._exec_lock.release()

    def _record_error(
        self,
        *,
        request_id: str,
        model_id: str,
        queue_wait_ms: int,
        error: StackError,
        degraded_actions: tuple[str, ...] = (),
    ) -> None:
        status = "cancelled" if error.code == "ERR-CLI-001" else "error"
        self.observer.record(
            MetricEvent.create(
                request_id=request_id,
                profile_id=self.profile.profile_id,
                model_id=model_id,
                backend=self.adapter.capabilities().backend,
                status=status,
                queue_wait_ms=queue_wait_ms,
                error_code=error.code,
                degraded_actions=degraded_actions,
            )
        )

    def _acquire_serialized_slot(
        self,
        *,
        cancel_event: threading.Event | None,
    ) -> tuple[int, tuple[str, ...]]:
        enqueued_at = self._clock()
        timeout = float(self.profile.request_timeout_sec)
        deadline = enqueued_at + timeout
        was_contended = False

        while not self._exec_lock.acquire(timeout=0.02):
            was_contended = True
            if cancel_event is not None and cancel_event.is_set():
                raise ClientDisconnectedError()
            if self._clock() >= deadline:
                raise GatewayTimeoutError(timeout)

        wait_ms = max(0, int((self._clock() - enqueued_at) * 1000))
        actions = ("serialized",) if was_contended else ()
        return wait_ms, actions

    def generate(
        self,
        request: GenerationRequest,
        *,
        request_id: str | None = None,
        cancel_event: threading.Event | None = None,
    ) -> RuntimeResponse:
        req_id = request_id or str(uuid.uuid4())
        degraded: tuple[str, ...] = ()
        queue_wait_ms = 0

        entry = self._models.get(request.model)
        if entry is None:
            err = ModelNotFoundError(request.model)
            self._record_error(request_id=req_id, model_id=request.model, queue_wait_ms=0, error=err)
            raise err

        try:
            validate_request_capabilities(
                request,
                self.adapter.capabilities(),
                allow_kv_q4_0=self.profile.allow_kv_q4_0,
            )
            decision = evaluate_memory_budget(
                self.profile,
                entry.weight_mb,
                min(request.max_tokens, entry.max_context_tokens),
                kv_mb_per_1k_tokens=self._kv_mb_per_1k_tokens,
            )
            degraded = decision.degraded_actions
        except StackError as exc:
            self._record_error(
                request_id=req_id,
                model_id=request.model,
                queue_wait_ms=0,
                error=exc,
                degraded_actions=degraded,
            )
            raise

        with self._state_lock:
            if self._pending_count >= self.profile.max_queue_depth:
                q_err = QueueFullError(self.profile.max_queue_depth)
                self._record_error(
                    request_id=req_id,
                    model_id=request.model,
                    queue_wait_ms=0,
                    error=q_err,
                    degraded_actions=degraded,
                )
                raise q_err
            self._pending_count += 1

        acquired = False
        try:
            queue_wait_ms, slot_actions = self._acquire_serialized_slot(cancel_event=cancel_event)
            acquired = True
            degraded = degraded + slot_actions

            if cancel_event is not None and cancel_event.is_set():
                raise ClientDisconnectedError()

            effective_req = GenerationRequest(
                model=request.model,
                messages=request.messages,
                max_tokens=decision.effective_max_tokens,
                temperature=request.temperature,
                json_schema=request.json_schema,
                cache_prefix=request.cache_prefix,
                kv_cache_quant=request.kv_cache_quant or self.profile.kv_cache_quant_default,
            )
            if not self.adapter.is_loaded():
                self.adapter.load(request.model)
            result = self.adapter.generate(effective_req)
            with self._state_lock:
                self._last_used_at = self._clock()

            self.observer.record(
                MetricEvent.create(
                    request_id=req_id,
                    profile_id=self.profile.profile_id,
                    model_id=request.model,
                    backend=self.adapter.capabilities().backend,
                    status="ok",
                    prompt_tokens=result.prompt_tokens,
                    completion_tokens=result.completion_tokens,
                    queue_wait_ms=queue_wait_ms,
                    ttft_ms=result.ttft_ms,
                    decode_tok_s=result.decode_tok_s,
                    prefix_cache_hit=result.prefix_cache_hit,
                    schema_valid=result.schema_valid,
                    degraded_actions=degraded,
                )
            )
            return RuntimeResponse(
                request_id=req_id,
                result=result,
                queue_wait_ms=queue_wait_ms,
                degraded_actions=degraded,
            )
        except StackError as exc:
            self._record_error(
                request_id=req_id,
                model_id=request.model,
                queue_wait_ms=queue_wait_ms,
                error=exc,
                degraded_actions=degraded,
            )
            raise
        finally:
            if acquired:
                self._exec_lock.release()
            with self._state_lock:
                self._pending_count -= 1
