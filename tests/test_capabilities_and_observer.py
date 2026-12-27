"""Tests for capability matrix enforcement (#14) and JSONL observer (#17)."""

from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest

from local_llm_stack.adapters import CapabilitySet, ChatMessage, GenerationRequest, MockAdapter
from local_llm_stack.capabilities import (
    AdapterRegistry,
    require_optional_capability,
    validate_request_capabilities,
)
from local_llm_stack.errors import ConfigurationError, UnsupportedCapabilityError
from local_llm_stack.observer import JsonlMetricLogger, MetricEvent


class TestCapabilitiesAndObserver(unittest.TestCase):
    def test_validate_supported_capabilities(self) -> None:
        caps = MockAdapter().capabilities()
        req = GenerationRequest(
            model="demo",
            messages=[ChatMessage(role="user", content="hi")],
            json_schema={"type": "object"},
            cache_prefix=True,
            kv_cache_quant="q8_0",
        )
        validate_request_capabilities(req, caps, allow_kv_q4_0=False)

    def test_fail_fast_on_unsupported_optional_capabilities(self) -> None:
        minimal_caps = CapabilitySet(backend="minimal")

        with self.assertRaises(UnsupportedCapabilityError) as ctx_schema:
            validate_request_capabilities(
                GenerationRequest(
                    model="demo",
                    messages=[ChatMessage(role="user", content="hi")],
                    json_schema={"type": "object"},
                ),
                minimal_caps,
            )
        self.assertEqual(ctx_schema.exception.code, "ERR-CAP-001")

        with self.assertRaises(UnsupportedCapabilityError):
            validate_request_capabilities(
                GenerationRequest(
                    model="demo",
                    messages=[ChatMessage(role="user", content="hi")],
                    cache_prefix=True,
                ),
                minimal_caps,
            )

        with self.assertRaises(UnsupportedCapabilityError):
            validate_request_capabilities(
                GenerationRequest(
                    model="demo",
                    messages=[ChatMessage(role="user", content="hi")],
                    kv_cache_quant="q8_0",
                ),
                minimal_caps,
            )

        with self.assertRaises(UnsupportedCapabilityError):
            require_optional_capability(minimal_caps, "lora_hot_swap", param="lora")

    def test_kv_q4_0_requires_profile_opt_in_and_backend_support(self) -> None:
        q4_caps = CapabilitySet(backend="llama_cpp", kv_cache_q8_0=True, kv_cache_q4_0=True)
        req = GenerationRequest(
            model="demo",
            messages=[ChatMessage(role="user", content="hi")],
            kv_cache_quant="q4_0",
        )
        with self.assertRaises(UnsupportedCapabilityError):
            validate_request_capabilities(req, q4_caps, allow_kv_q4_0=False)

        validate_request_capabilities(req, q4_caps, allow_kv_q4_0=True)

        no_q4_caps = CapabilitySet(backend="mock", kv_cache_q8_0=True, kv_cache_q4_0=False)
        with self.assertRaises(UnsupportedCapabilityError):
            validate_request_capabilities(req, no_q4_caps, allow_kv_q4_0=True)

    def test_invalid_kv_quant_raises_configuration_error(self) -> None:
        with self.assertRaises(ConfigurationError):
            validate_request_capabilities(
                GenerationRequest(
                    model="demo",
                    messages=[ChatMessage(role="user", content="hi")],
                    kv_cache_quant="q2_k",
                ),
                MockAdapter().capabilities(),
            )

    def test_adapter_registry_switch_and_missing(self) -> None:
        registry = AdapterRegistry()
        registry.register("mock", MockAdapter)
        registry.register(
            "mock_alt",
            lambda: MockAdapter(capability_set=CapabilitySet(backend="mock_alt", json_schema=False)),
        )
        self.assertEqual(registry.available_backends(), ("mock", "mock_alt"))
        self.assertEqual(registry.create("mock").capabilities().backend, "mock")
        self.assertEqual(registry.create("mock_alt").capabilities().backend, "mock_alt")
        with self.assertRaises(ConfigurationError):
            registry.create("unknown")

    def test_jsonl_observer_writes_metrics_without_content_and_summarizes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            logger = JsonlMetricLogger(Path(tmp))
            e1 = MetricEvent.create(
                profile_id="tier1_default",
                model_id="demo",
                backend="mock",
                status="ok",
                timestamp="2026-12-27T07:50:00.000Z",
                prompt_tokens=12,
                completion_tokens=8,
                ttft_ms=20,
                decode_tok_s=25.0,
                prefix_cache_hit=False,
                schema_valid=True,
                swap_delta_mb=0,
            )
            e2 = MetricEvent.create(
                profile_id="tier1_default",
                model_id="demo",
                backend="mock",
                status="error",
                timestamp="2026-12-27T07:50:01.000Z",
                ttft_ms=10,
                decode_tok_s=20.0,
                prefix_cache_hit=True,
                schema_valid=True,
                error_code="ERR-MEM-001",
                degraded_actions=("context_shrunk",),
                swap_delta_mb=0,
            )
            log_path = logger.record(e1)
            logger.record(e2)

            self.assertEqual(log_path.name, "metrics-2026-12-27.jsonl")
            lines = log_path.read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(lines), 2)
            parsed = json.loads(lines[0])
            expected_keys = {
                "request_id",
                "timestamp",
                "profile_id",
                "model_id",
                "backend",
                "quant",
                "prompt_tokens",
                "completion_tokens",
                "queue_wait_ms",
                "ttft_ms",
                "decode_tok_s",
                "peak_rss_mb",
                "swap_delta_mb",
                "prefix_cache_hit",
                "schema_valid",
                "thermal_state",
                "status",
                "error_code",
                "degraded_actions",
            }
            self.assertEqual(set(parsed.keys()), expected_keys)
            self.assertNotIn("messages", parsed)
            self.assertNotIn("content", parsed)
            self.assertNotIn("prompt", parsed)
            self.assertNotIn("response", parsed)

            summary = logger.summary()
            self.assertEqual(summary["request_count"], 2)
            self.assertEqual(summary["error_count"], 1)
            self.assertEqual(summary["ttft_ms_p50"], 10.0)
            self.assertEqual(summary["ttft_ms_p95"], 20.0)
            self.assertEqual(summary["prefix_cache_hit_rate"], 0.5)
            self.assertEqual(summary["schema_valid_rate"], 1.0)
            self.assertEqual(summary["oom_reject_count"], 1)
            self.assertEqual(summary["swap_delta_mb_max"], 0)


if __name__ == "__main__":
    unittest.main()
