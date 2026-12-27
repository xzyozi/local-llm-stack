"""Tests for typed configuration loader and MockAdapter."""

from __future__ import annotations

from pathlib import Path
import unittest

from local_llm_stack.adapters import ChatMessage, GenerationRequest, MockAdapter
from local_llm_stack.config import ModelEntry, RuntimeProfile, load_runtime_profile
from local_llm_stack.errors import ConfigurationError


class TestConfigAndMock(unittest.TestCase):
    def test_load_example_tier1_profile(self) -> None:
        profile_path = Path("config/example.tier1.json")
        profile = load_runtime_profile(profile_path)
        self.assertEqual(profile.tier, "tier1")
        self.assertEqual(profile.bind_host, "127.0.0.1")
        self.assertEqual(profile.kv_cache_quant_default, "q8_0")
        self.assertFalse(profile.log_content_opt_in)
        self.assertEqual(profile.available_memory_budget_mb, 11264)

    def test_reject_non_loopback_bind_host(self) -> None:
        with self.assertRaises(ConfigurationError):
            RuntimeProfile(profile_id="bad", total_memory_mb=16384, bind_host="0.0.0.0")

    def test_reject_unsupported_memory(self) -> None:
        with self.assertRaises(ConfigurationError):
            RuntimeProfile(profile_id="small", total_memory_mb=8192)

    def test_reject_secret_literal_in_auth_token_env(self) -> None:
        with self.assertRaises(ConfigurationError):
            RuntimeProfile(profile_id="bad_auth", total_memory_mb=16384, auth_token_env="sk-literal-secret")

    def test_reject_q4_without_opt_in(self) -> None:
        with self.assertRaises(ConfigurationError):
            RuntimeProfile(
                profile_id="bad_kv",
                total_memory_mb=16384,
                kv_cache_quant_default="q4_0",
                allow_kv_q4_0=False,
            )

    def test_model_entry_validation(self) -> None:
        entry = ModelEntry(
            model_id="sample-model",
            backend_format="gguf",
            source_url="https://example.invalid/model",
            revision="main",
            sha256="a" * 64,
            license="Apache-2.0",
            local_path="sample-model/model.gguf",
            weight_mb=5000,
        )
        self.assertEqual(entry.max_context_tokens, 4096)

        with self.assertRaises(ConfigurationError):
            ModelEntry(
                model_id="bad-path",
                backend_format="gguf",
                source_url="https://example.invalid/model",
                revision="main",
                sha256="a" * 64,
                license="Apache-2.0",
                local_path="../escape.gguf",
                weight_mb=5000,
            )

    def test_mock_adapter_lifecycle_and_capabilities(self) -> None:
        adapter = MockAdapter()
        caps = adapter.capabilities().to_dict()
        self.assertEqual(caps["backend"], "mock")
        self.assertTrue(caps["core"]["chat_completions"])
        self.assertFalse(caps["optional"]["lora_hot_swap"])
        self.assertFalse(adapter.is_loaded())

        req = GenerationRequest(
            model="demo",
            messages=[ChatMessage(role="user", content="hello world")],
            cache_prefix=True,
        )
        first = adapter.generate(req)
        second = adapter.generate(req)
        self.assertTrue(adapter.is_loaded())
        self.assertFalse(first.prefix_cache_hit)
        self.assertTrue(second.prefix_cache_hit)
        self.assertLess(second.ttft_ms, first.ttft_ms)

        adapter.unload()
        self.assertFalse(adapter.is_loaded())


if __name__ == "__main__":
    unittest.main()
