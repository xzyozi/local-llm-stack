"""Tests for runtime guard/queue/TTL/cancellation (#16) and HTTP gateway (#15)."""

from __future__ import annotations

import http.client
import json
import os
from pathlib import Path
import tempfile
import threading
import time
import unittest

from local_llm_stack.adapters import CapabilitySet, ChatMessage, GenerationRequest, MockAdapter
from local_llm_stack.adapters.base import GenerationResult
from local_llm_stack.config import ModelEntry, RuntimeProfile
from local_llm_stack.errors import (
    ClientDisconnectedError,
    MemoryBudgetExceededError,
    QueueFullError,
)
from local_llm_stack.gateway import GatewayHTTPServer
from local_llm_stack.observer import JsonlMetricLogger
from local_llm_stack.runtime import GatewayRuntime, evaluate_memory_budget


class _SlowMockAdapter(MockAdapter):
    def __init__(self, delay_sec: float) -> None:
        super().__init__()
        self._delay_sec = delay_sec

    def generate(self, request: GenerationRequest) -> GenerationResult:
        time.sleep(self._delay_sec)
        return super().generate(request)


def _sample_model(weight_mb: int = 5000) -> ModelEntry:
    return ModelEntry(
        model_id="demo",
        backend_format="gguf",
        source_url="https://example.invalid/demo",
        revision="main",
        sha256="b" * 64,
        license="Apache-2.0",
        local_path="demo/model.gguf",
        weight_mb=weight_mb,
        max_context_tokens=4096,
    )


class TestRuntimeAndGateway(unittest.TestCase):
    def test_memory_budget_ok_shrink_and_reject(self) -> None:
        profile = RuntimeProfile(
            profile_id="t1",
            total_memory_mb=16384,
            reserved_memory_mb=4096,
            safety_margin_mb=1024,
        )
        ok = evaluate_memory_budget(profile, model_weight_mb=5000, requested_max_tokens=4096)
        self.assertEqual(ok.degraded_actions, ())

        shrunk = evaluate_memory_budget(profile, model_weight_mb=11000, requested_max_tokens=4096)
        self.assertIn("context_shrunk", shrunk.degraded_actions)
        self.assertLess(shrunk.effective_max_tokens, 4096)

        with self.assertRaises(MemoryBudgetExceededError):
            evaluate_memory_budget(profile, model_weight_mb=11260, requested_max_tokens=4096)

    def test_idle_ttl_unload_and_cancellation(self) -> None:
        now = [100.0]
        with tempfile.TemporaryDirectory() as tmp:
            profile = RuntimeProfile(profile_id="t1", total_memory_mb=16384, idle_ttl_sec=30)
            adapter = MockAdapter()
            runtime = GatewayRuntime(
                profile=profile,
                adapter=adapter,
                observer=JsonlMetricLogger(Path(tmp)),
                models={"demo": _sample_model()},
                clock=lambda: now[0],
            )
            req = GenerationRequest(model="demo", messages=[ChatMessage(role="user", content="hello")])
            runtime.generate(req)
            self.assertTrue(adapter.is_loaded())
            self.assertFalse(runtime.maybe_unload_idle())

            now[0] = 131.0
            self.assertTrue(runtime.maybe_unload_idle())
            self.assertFalse(adapter.is_loaded())

            cancel = threading.Event()
            cancel.set()
            with self.assertRaises(ClientDisconnectedError):
                runtime.generate(req, cancel_event=cancel)

    def test_queue_full_returns_429_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            profile = RuntimeProfile(profile_id="t1", total_memory_mb=16384, max_queue_depth=1)
            runtime = GatewayRuntime(
                profile=profile,
                adapter=_SlowMockAdapter(delay_sec=0.2),
                observer=JsonlMetricLogger(Path(tmp)),
                models={"demo": _sample_model()},
            )
            req = GenerationRequest(model="demo", messages=[ChatMessage(role="user", content="slow")])
            worker = threading.Thread(target=runtime.generate, args=(req,))
            worker.start()
            time.sleep(0.05)
            with self.assertRaises(QueueFullError):
                runtime.generate(req)
            worker.join(timeout=2.0)

    def test_http_gateway_endpoints_and_security(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            os.environ["LLS_TEST_TOKEN"] = "secret-token-value"
            try:
                profile = RuntimeProfile(
                    profile_id="t1",
                    total_memory_mb=16384,
                    bind_host="127.0.0.1",
                    auth_token_env="LLS_TEST_TOKEN",
                )
                adapter = MockAdapter(
                    capability_set=CapabilitySet(
                        backend="mock",
                        json_schema=True,
                        prefix_caching=True,
                        kv_cache_q8_0=True,
                    )
                )
                runtime = GatewayRuntime(
                    profile=profile,
                    adapter=adapter,
                    observer=JsonlMetricLogger(Path(tmp)),
                    models={"demo": _sample_model()},
                )
                server = GatewayHTTPServer(runtime, host="127.0.0.1", port=0)
                port = server.server_address[1]
                thread = threading.Thread(target=server.serve_forever, daemon=True)
                thread.start()
                try:
                    # Missing token -> 401
                    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                    conn.request("GET", "/health")
                    res = conn.getresponse()
                    self.assertEqual(res.status, 401)
                    body = json.loads(res.read().decode("utf-8"))
                    self.assertEqual(body["error"]["code"], "ERR-AUTH-001")
                    conn.close()

                    auth = {"Authorization": "Bearer secret-token-value"}

                    # Invalid Host -> 403
                    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                    conn.putrequest("GET", "/health", skip_host=True)
                    conn.putheader("Host", "evil.example")
                    conn.putheader("Authorization", "Bearer secret-token-value")
                    conn.endheaders()
                    res = conn.getresponse()
                    self.assertEqual(res.status, 403)
                    body = json.loads(res.read().decode("utf-8"))
                    self.assertEqual(body["error"]["code"], "ERR-SEC-001")
                    conn.close()

                    # Embeddings stub -> 501
                    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                    conn.request("POST", "/v1/embeddings", body="{}", headers=auth)
                    res = conn.getresponse()
                    self.assertEqual(res.status, 501)
                    body = json.loads(res.read().decode("utf-8"))
                    self.assertEqual(body["error"]["code"], "ERR-EMB-001")
                    conn.close()

                    # Chat completion -> 200
                    payload = json.dumps(
                        {
                            "model": "demo",
                            "messages": [{"role": "user", "content": "super-secret-prompt"}],
                            "cache_prefix": True,
                        }
                    )
                    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                    conn.request(
                        "POST",
                        "/v1/chat/completions",
                        body=payload,
                        headers={**auth, "Content-Type": "application/json"},
                    )
                    res = conn.getresponse()
                    self.assertEqual(res.status, 200)
                    req_id = res.getheader("X-Request-Id")
                    self.assertIsNotNone(req_id)
                    data = json.loads(res.read().decode("utf-8"))
                    self.assertEqual(data["object"], "chat.completion")
                    self.assertEqual(data["x_lls"]["backend"], "mock")
                    conn.close()

                    # Verify /metrics, /models, /capabilities, /health
                    for path in ("/health", "/metrics", "/capabilities", "/v1/models"):
                        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                        conn.request("GET", path, headers=auth)
                        res = conn.getresponse()
                        self.assertEqual(res.status, 200, path)
                        res.read()
                        conn.close()

                    # Ensure prompt body was NOT persisted to JSONL
                    jsonl_files = list(Path(tmp).glob("*.jsonl"))
                    self.assertEqual(len(jsonl_files), 1)
                    log_text = jsonl_files[0].read_text(encoding="utf-8")
                    self.assertNotIn("super-secret-prompt", log_text)
                finally:
                    server.shutdown()
                    server.server_close()
            finally:
                os.environ.pop("LLS_TEST_TOKEN", None)


if __name__ == "__main__":
    unittest.main()
