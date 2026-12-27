"""Standard benchmark suite and MVP DoD evaluator (Issue #19)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from local_llm_stack.adapters.base import ChatMessage, GenerationRequest
from local_llm_stack.errors import StackError
from local_llm_stack.runtime import GatewayRuntime


@dataclass(frozen=True)
class BenchmarkCase:
    """Single reproducible benchmark scenario."""

    case_id: str
    category: str
    messages: tuple[ChatMessage, ...]
    max_tokens: int = 128
    json_schema: Mapping[str, Any] | None = None
    cache_prefix: bool = False


@dataclass(frozen=True)
class BenchmarkCaseResult:
    """Measured outcome for a single benchmark case."""

    case_id: str
    category: str
    ok: bool
    ttft_ms: int | None
    decode_tok_s: float | None
    schema_valid: bool | None
    prefix_cache_hit: bool | None
    error_code: str | None = None


@dataclass(frozen=True)
class BenchmarkReport:
    """Aggregated benchmark summary and MVP DoD checks."""

    backend: str
    model_id: str
    total_cases: int
    error_count: int
    schema_valid_rate: float | None
    prefix_ttft_reduction_pct: float | None
    results: tuple[BenchmarkCaseResult, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "backend": self.backend,
            "model_id": self.model_id,
            "total_cases": self.total_cases,
            "error_count": self.error_count,
            "schema_valid_rate": self.schema_valid_rate,
            "prefix_ttft_reduction_pct": self.prefix_ttft_reduction_pct,
            "dod": {
                "zero_errors": self.error_count == 0,
                "schema_100pct": self.schema_valid_rate in (None, 1.0),
                "prefix_reduction_measured": self.prefix_ttft_reduction_pct is not None,
            },
            "results": [
                {
                    "case_id": r.case_id,
                    "category": r.category,
                    "ok": r.ok,
                    "ttft_ms": r.ttft_ms,
                    "decode_tok_s": r.decode_tok_s,
                    "schema_valid": r.schema_valid,
                    "prefix_cache_hit": r.prefix_cache_hit,
                    "error_code": r.error_code,
                }
                for r in self.results
            ],
        }


def default_benchmark_suite() -> tuple[BenchmarkCase, ...]:
    """Minimal standard suite covering extraction, summary, and prefix reuse."""
    shared_system = ChatMessage(
        role="system",
        content=(
            "You are a concise local assistant. Follow instructions strictly and return factual answers. " * 4
        ).strip(),
    )
    schema: dict[str, Any] = {
        "type": "object",
        "required": ["status"],
        "properties": {"status": {"type": "string"}},
    }
    return (
        BenchmarkCase(
            case_id="extract-001",
            category="structured_extraction",
            messages=(shared_system, ChatMessage(role="user", content="Return status ok as JSON.")),
            json_schema=schema,
            max_tokens=64,
        ),
        BenchmarkCase(
            case_id="summary-001",
            category="summarization",
            messages=(shared_system, ChatMessage(role="user", content="Summarize local inference boundaries.")),
            max_tokens=128,
        ),
        BenchmarkCase(
            case_id="prefix-cold",
            category="prefix_reuse",
            messages=(shared_system, ChatMessage(role="user", content="First question with shared prefix.")),
            cache_prefix=True,
            max_tokens=64,
        ),
        BenchmarkCase(
            case_id="prefix-warm",
            category="prefix_reuse",
            messages=(shared_system, ChatMessage(role="user", content="Second question reusing shared prefix.")),
            cache_prefix=True,
            max_tokens=64,
        ),
    )


def run_benchmark(
    runtime: GatewayRuntime,
    model_id: str,
    suite: Sequence[BenchmarkCase] | None = None,
) -> BenchmarkReport:
    """Execute benchmark cases against any backend through GatewayRuntime."""
    cases = tuple(suite) if suite is not None else default_benchmark_suite()
    results: list[BenchmarkCaseResult] = []
    prefix_ttfts: list[int] = []

    for case in cases:
        req = GenerationRequest(
            model=model_id,
            messages=case.messages,
            max_tokens=case.max_tokens,
            json_schema=case.json_schema,
            cache_prefix=case.cache_prefix,
        )
        try:
            resp = runtime.generate(req)
            res = resp.result
            results.append(
                BenchmarkCaseResult(
                    case_id=case.case_id,
                    category=case.category,
                    ok=True,
                    ttft_ms=res.ttft_ms,
                    decode_tok_s=res.decode_tok_s,
                    schema_valid=res.schema_valid,
                    prefix_cache_hit=res.prefix_cache_hit,
                )
            )
            if case.category == "prefix_reuse":
                prefix_ttfts.append(res.ttft_ms)
        except StackError as exc:
            results.append(
                BenchmarkCaseResult(
                    case_id=case.case_id,
                    category=case.category,
                    ok=False,
                    ttft_ms=None,
                    decode_tok_s=None,
                    schema_valid=None,
                    prefix_cache_hit=None,
                    error_code=exc.code,
                )
            )

    error_count = sum(1 for r in results if not r.ok)
    schema_checks = [r.schema_valid for r in results if r.schema_valid is not None]
    schema_rate = sum(1 for flag in schema_checks if flag) / len(schema_checks) if schema_checks else None
    reduction_pct: float | None = None
    if len(prefix_ttfts) >= 2 and prefix_ttfts[0] > 0:
        reduction_pct = round(((prefix_ttfts[0] - prefix_ttfts[-1]) / prefix_ttfts[0]) * 100.0, 2)

    return BenchmarkReport(
        backend=runtime.adapter.capabilities().backend,
        model_id=model_id,
        total_cases=len(results),
        error_count=error_count,
        schema_valid_rate=schema_rate,
        prefix_ttft_reduction_pct=reduction_pct,
        results=tuple(results),
    )
