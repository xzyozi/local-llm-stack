"""Tests for llama.cpp adapter helpers (#18), model SHA256, GBNF, and benchmark (#19)."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from local_llm_stack.adapters import (
    LlamaCppAdapter,
    LlamaCppConfig,
    MockAdapter,
    build_server_command,
    json_schema_to_gbnf,
    validate_json_against_schema,
)
from local_llm_stack.benchmark import run_benchmark
from local_llm_stack.config import ModelEntry, RuntimeProfile
from local_llm_stack.errors import ConfigurationError
from local_llm_stack.models import load_model_manifest, verify_model_file
from local_llm_stack.observer import JsonlMetricLogger
from local_llm_stack.runtime import GatewayRuntime


class TestLlamaCppAndBenchmark(unittest.TestCase):
    def test_model_manifest_and_sha256_verification(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            models_dir = Path(tmp)
            model_file = models_dir / "demo" / "model.gguf"
            model_file.parent.mkdir(parents=True)
            payload = b"fake-gguf-content"
            model_file.write_bytes(payload)
            digest = hashlib.sha256(payload).hexdigest()

            manifest = models_dir / "manifest.json"
            manifest.write_text(
                json.dumps(
                    {
                        "models": [
                            {
                                "model_id": "demo",
                                "backend_format": "gguf",
                                "source_url": "https://example.invalid/demo",
                                "revision": "v1",
                                "sha256": digest,
                                "license": "Apache-2.0",
                                "local_path": "demo/model.gguf",
                                "weight_mb": 5000,
                            }
                        ]
                    }
                ),
                encoding="utf-8",
            )
            loaded = load_model_manifest(manifest)
            resolved = verify_model_file(loaded["demo"], models_dir)
            self.assertEqual(resolved, model_file.resolve())

            bad_entry = ModelEntry(
                model_id="demo",
                backend_format="gguf",
                source_url="https://example.invalid/demo",
                revision="v1",
                sha256="0" * 64,
                license="Apache-2.0",
                local_path="demo/model.gguf",
                weight_mb=5000,
            )
            with self.assertRaises(ConfigurationError):
                verify_model_file(bad_entry, models_dir)

    def test_json_schema_to_gbnf_and_validator(self) -> None:
        schema = {
            "type": "object",
            "required": ["status"],
            "properties": {
                "status": {"enum": ["ok", "ng"]},
                "count": {"type": "integer"},
            },
        }
        grammar = json_schema_to_gbnf(schema)
        self.assertIn("root ::=", grammar)
        self.assertIn(r'"\"status\""', grammar)
        self.assertTrue(validate_json_against_schema('{"status":"ok","count":2}', schema))
        self.assertFalse(validate_json_against_schema('{"status":"bad"}', schema))
        self.assertFalse(validate_json_against_schema("not-json", schema))

        with self.assertRaises(ConfigurationError):
            json_schema_to_gbnf({"type": "unknown_type"})

    def test_llama_cpp_command_and_missing_binary_guard(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = LlamaCppConfig(models_dir=Path(tmp), binary_path="missing-llama-server", threads=6)
            cmd = build_server_command(cfg, Path(tmp) / "m.gguf")
            self.assertIn("--parallel", cmd)
            self.assertIn("q8_0", cmd)
            self.assertIn("--threads", cmd)

            entry = ModelEntry(
                model_id="demo",
                backend_format="gguf",
                source_url="https://example.invalid/demo",
                revision="v1",
                sha256="c" * 64,
                license="Apache-2.0",
                local_path="demo/m.gguf",
                weight_mb=5000,
            )
            adapter = LlamaCppAdapter(config=cfg, models={"demo": entry})
            caps = adapter.capabilities().to_dict()
            self.assertEqual(caps["backend"], "llama_cpp")
            self.assertTrue(caps["optional"]["json_schema"])
            self.assertTrue(caps["optional"]["kv_cache_q8_0"])
            with self.assertRaises(ConfigurationError):
                adapter.load("demo")

    def test_benchmark_suite_runs_and_checks_dod(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            entry = ModelEntry(
                model_id="demo",
                backend_format="gguf",
                source_url="https://example.invalid/demo",
                revision="v1",
                sha256="d" * 64,
                license="Apache-2.0",
                local_path="demo/m.gguf",
                weight_mb=5000,
            )
            runtime = GatewayRuntime(
                profile=RuntimeProfile(profile_id="t1", total_memory_mb=16384),
                adapter=MockAdapter(),
                observer=JsonlMetricLogger(Path(tmp)),
                models={"demo": entry},
            )
            report = run_benchmark(runtime, "demo")
            payload = report.to_dict()
            self.assertEqual(payload["total_cases"], 4)
            self.assertEqual(payload["error_count"], 0)
            self.assertEqual(payload["schema_valid_rate"], 1.0)
            self.assertTrue(payload["dod"]["zero_errors"])
            self.assertTrue(payload["dod"]["schema_100pct"])
            self.assertIsNotNone(payload["prefix_ttft_reduction_pct"])
            self.assertGreater(payload["prefix_ttft_reduction_pct"], 0.0)


if __name__ == "__main__":
    unittest.main()
