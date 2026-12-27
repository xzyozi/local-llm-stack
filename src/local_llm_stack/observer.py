"""Privacy-first JSONL metrics observer aligned with LLS-DS-001 METRIC_EVENT."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import threading
from typing import Any
import uuid


def utc_now_iso() -> str:
    """Return current UTC timestamp in ISO 8601 format with millisecond precision."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def _percentile(values: list[float], pct: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    rank = max(0, math.ceil((pct / 100.0) * len(ordered)) - 1)
    return float(ordered[rank])


@dataclass(frozen=True)
class MetricEvent:
    """Single JSONL metric record (intentionally omits prompt/response text)."""

    request_id: str
    timestamp: str
    profile_id: str
    model_id: str
    backend: str
    status: str
    quant: str | None = None
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    queue_wait_ms: int = 0
    ttft_ms: int | None = None
    decode_tok_s: float | None = None
    peak_rss_mb: int | None = None
    swap_delta_mb: int | None = None
    prefix_cache_hit: bool | None = None
    schema_valid: bool | None = None
    thermal_state: str | None = None
    error_code: str | None = None
    degraded_actions: tuple[str, ...] = ()

    @classmethod
    def create(
        cls,
        *,
        profile_id: str,
        model_id: str,
        backend: str,
        status: str,
        request_id: str | None = None,
        timestamp: str | None = None,
        quant: str | None = None,
        prompt_tokens: int | None = None,
        completion_tokens: int | None = None,
        queue_wait_ms: int = 0,
        ttft_ms: int | None = None,
        decode_tok_s: float | None = None,
        peak_rss_mb: int | None = None,
        swap_delta_mb: int | None = None,
        prefix_cache_hit: bool | None = None,
        schema_valid: bool | None = None,
        thermal_state: str | None = None,
        error_code: str | None = None,
        degraded_actions: tuple[str, ...] = (),
    ) -> MetricEvent:
        return cls(
            request_id=request_id or str(uuid.uuid4()),
            timestamp=timestamp or utc_now_iso(),
            profile_id=profile_id,
            model_id=model_id,
            backend=backend,
            status=status,
            quant=quant,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            queue_wait_ms=queue_wait_ms,
            ttft_ms=ttft_ms,
            decode_tok_s=decode_tok_s,
            peak_rss_mb=peak_rss_mb,
            swap_delta_mb=swap_delta_mb,
            prefix_cache_hit=prefix_cache_hit,
            schema_valid=schema_valid,
            thermal_state=thermal_state,
            error_code=error_code,
            degraded_actions=degraded_actions,
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "request_id": self.request_id,
            "timestamp": self.timestamp,
            "profile_id": self.profile_id,
            "model_id": self.model_id,
            "backend": self.backend,
            "quant": self.quant,
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "queue_wait_ms": self.queue_wait_ms,
            "ttft_ms": self.ttft_ms,
            "decode_tok_s": self.decode_tok_s,
            "peak_rss_mb": self.peak_rss_mb,
            "swap_delta_mb": self.swap_delta_mb,
            "prefix_cache_hit": self.prefix_cache_hit,
            "schema_valid": self.schema_valid,
            "thermal_state": self.thermal_state,
            "status": self.status,
            "error_code": self.error_code,
            "degraded_actions": list(self.degraded_actions),
        }


class JsonlMetricLogger:
    """Thread-safe daily JSONL logger that never stores prompt/response bodies."""

    def __init__(self, log_dir: Path) -> None:
        self._log_dir = log_dir
        self._lock = threading.Lock()
        self._events: list[MetricEvent] = []

    def _log_path_for(self, timestamp: str) -> Path:
        day = timestamp[:10]
        return self._log_dir / f"metrics-{day}.jsonl"

    def record(self, event: MetricEvent) -> Path:
        payload = json.dumps(event.to_dict(), ensure_ascii=False, separators=(",", ":"))
        path = self._log_path_for(event.timestamp)
        with self._lock:
            self._log_dir.mkdir(parents=True, exist_ok=True)
            with path.open("a", encoding="utf-8", newline="\n") as fp:
                fp.write(payload + "\n")
            self._events.append(event)
        return path

    def summary(self, *, window: str = "process") -> dict[str, Any]:
        """Compute /metrics summary payload without any content fields."""
        with self._lock:
            events = list(self._events)

        request_count = len(events)
        error_count = sum(1 for e in events if e.status != "ok")
        ttft_values = [float(e.ttft_ms) for e in events if e.ttft_ms is not None]
        decode_values = [e.decode_tok_s for e in events if e.decode_tok_s is not None]
        cache_flags = [e.prefix_cache_hit for e in events if e.prefix_cache_hit is not None]
        schema_flags = [e.schema_valid for e in events if e.schema_valid is not None]
        swap_values = [e.swap_delta_mb for e in events if e.swap_delta_mb is not None]
        oom_reject_count = sum(1 for e in events if e.error_code == "ERR-MEM-001")

        return {
            "window": window,
            "request_count": request_count,
            "error_count": error_count,
            "ttft_ms_p50": _percentile(ttft_values, 50),
            "ttft_ms_p95": _percentile(ttft_values, 95),
            "decode_tok_s_p50": _percentile(decode_values, 50),
            "prefix_cache_hit_rate": (
                sum(1 for flag in cache_flags if flag) / len(cache_flags) if cache_flags else None
            ),
            "schema_valid_rate": (
                sum(1 for flag in schema_flags if flag) / len(schema_flags) if schema_flags else None
            ),
            "oom_reject_count": oom_reject_count,
            "swap_delta_mb_max": max(swap_values) if swap_values else None,
        }
