"""llama.cpp (GGUF) Layer 2 adapter (primary backend per ADR-007)."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
import http.client
import json
from pathlib import Path
import shutil
import subprocess
import time
from typing import Any

from local_llm_stack.adapters.base import (
    CapabilitySet,
    EngineAdapter,
    GenerationRequest,
    GenerationResult,
)
from local_llm_stack.adapters.gbnf import json_schema_to_gbnf, validate_json_against_schema
from local_llm_stack.config import ModelEntry
from local_llm_stack.errors import ConfigurationError, StackError
from local_llm_stack.models import verify_model_file


@dataclass(frozen=True)
class LlamaCppConfig:
    """Process configuration for llama-server."""

    models_dir: Path
    binary_path: str = "llama-server"
    host: str = "127.0.0.1"
    port: int = 8081
    ctx_size: int = 4096
    kv_cache_quant: str = "q8_0"
    threads: int | None = None
    n_gpu_layers: int | None = None
    startup_timeout_sec: float = 30.0
    request_timeout_sec: float = 120.0

    def __post_init__(self) -> None:
        if self.host not in {"127.0.0.1", "::1"}:
            raise ConfigurationError("llama-server host must be loopback only.", param="host")
        if self.kv_cache_quant not in {"q8_0", "q4_0", "f16"}:
            raise ConfigurationError(f"Unsupported kv_cache_quant: '{self.kv_cache_quant}'.", param="kv_cache_quant")


def build_server_command(
    config: LlamaCppConfig,
    model_path: Path,
    *,
    kv_cache_quant: str | None = None,
) -> list[str]:
    """Build llama-server CLI arguments enforcing parallel=1 and KV quantization."""
    kv = kv_cache_quant or config.kv_cache_quant
    cmd = [
        config.binary_path,
        "--model",
        str(model_path),
        "--host",
        config.host,
        "--port",
        str(config.port),
        "--ctx-size",
        str(config.ctx_size),
        "--parallel",
        "1",
        "--cache-type-k",
        kv,
        "--cache-type-v",
        kv,
    ]
    if config.threads is not None:
        cmd.extend(["--threads", str(config.threads)])
    if config.n_gpu_layers is not None:
        cmd.extend(["--n-gpu-layers", str(config.n_gpu_layers)])
    return cmd


class LlamaCppAdapter(EngineAdapter):
    """Subprocess adapter managing a local llama-server instance."""

    def __init__(
        self,
        *,
        config: LlamaCppConfig,
        models: Mapping[str, ModelEntry],
    ) -> None:
        self._config = config
        self._models = dict(models)
        self._process: subprocess.Popen[bytes] | None = None
        self._loaded_model: str | None = None
        self._capabilities = CapabilitySet(
            backend="llama_cpp",
            json_schema=True,
            prefix_caching=True,
            kv_cache_q8_0=True,
            kv_cache_q4_0=True,
            embeddings=False,
            lora_hot_swap=False,
            streaming=False,
        )

    def capabilities(self) -> CapabilitySet:
        return self._capabilities

    def is_loaded(self) -> bool:
        return self._process is not None and self._process.poll() is None and self._loaded_model is not None

    def _wait_for_health(self) -> None:
        deadline = time.monotonic() + self._config.startup_timeout_sec
        while time.monotonic() < deadline:
            if self._process is not None and self._process.poll() is not None:
                raise StackError("llama-server exited before becoming healthy.")
            try:
                conn = http.client.HTTPConnection(self._config.host, self._config.port, timeout=1.0)
                conn.request("GET", "/health")
                resp = conn.getresponse()
                resp.read()
                conn.close()
                if resp.status == 200:
                    return
            except OSError:
                pass
            time.sleep(0.2)
        self.unload()
        raise StackError("Timed out waiting for llama-server /health.")

    def load(self, model_id: str) -> None:
        entry = self._models.get(model_id)
        if entry is None:
            raise ConfigurationError(f"Unknown model_id '{model_id}'.", param="model")
        if shutil.which(self._config.binary_path) is None and not Path(self._config.binary_path).is_file():
            raise ConfigurationError(
                f"llama-server binary not found: '{self._config.binary_path}'.",
                param="binary_path",
            )
        model_path = verify_model_file(entry, self._config.models_dir)
        if self.is_loaded():
            if self._loaded_model == model_id:
                return
            self.unload()

        cmd = build_server_command(self._config, model_path)
        self._process = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self._loaded_model = model_id
        self._wait_for_health()

    def unload(self) -> None:
        proc = self._process
        self._process = None
        self._loaded_model = None
        if proc is None:
            return
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=5.0)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=5.0)

    def generate(self, request: GenerationRequest) -> GenerationResult:
        if not self.is_loaded() or self._loaded_model != request.model:
            self.load(request.model)

        payload: dict[str, Any] = {
            "model": request.model,
            "messages": [{"role": m.role, "content": m.content} for m in request.messages],
            "max_tokens": request.max_tokens,
            "temperature": request.temperature,
            "stream": False,
            "cache_prompt": request.cache_prefix,
        }
        if request.json_schema is not None:
            payload["grammar"] = json_schema_to_gbnf(request.json_schema)

        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        started = time.monotonic()
        conn = http.client.HTTPConnection(
            self._config.host,
            self._config.port,
            timeout=self._config.request_timeout_sec,
        )
        try:
            conn.request("POST", "/v1/chat/completions", body=body, headers={"Content-Type": "application/json"})
            resp = conn.getresponse()
            raw = resp.read().decode("utf-8")
        finally:
            conn.close()

        if resp.status >= 400:
            raise StackError(f"llama-server returned HTTP {resp.status}: {raw[:200]}")

        data = json.loads(raw)
        elapsed_ms = max(1, int((time.monotonic() - started) * 1000))
        choice = data["choices"][0]
        content = str(choice["message"]["content"])
        usage = data.get("usage", {})
        timings = data.get("timings", {})

        prompt_tokens = int(usage.get("prompt_tokens", 0))
        completion_tokens = int(usage.get("completion_tokens", 0))
        ttft_ms = int(timings.get("prompt_ms", elapsed_ms))
        decode_tok_s = float(
            timings.get("predicted_per_second", (completion_tokens / (elapsed_ms / 1000.0)) if elapsed_ms else 0.0)
        )
        prefix_hit: bool | None = None
        if request.cache_prefix and "cache_n" in timings:
            prefix_hit = int(timings["cache_n"]) > 0

        schema_valid: bool | None = None
        if request.json_schema is not None:
            schema_valid = validate_json_against_schema(content, request.json_schema)

        return GenerationResult(
            content=content,
            model=request.model,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            ttft_ms=ttft_ms,
            decode_tok_s=decode_tok_s,
            prefix_cache_hit=prefix_hit,
            schema_valid=schema_valid,
            finish_reason=str(choice.get("finish_reason", "stop")),
        )
