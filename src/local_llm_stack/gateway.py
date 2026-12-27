"""localhost-only HTTP API gateway aligned with LLS-IF-001."""

from __future__ import annotations

from collections.abc import Iterable
import hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import threading
import time
from typing import Any
import uuid

from local_llm_stack.adapters.base import ChatMessage, GenerationRequest
from local_llm_stack.errors import (
    AuthenticationError,
    ConfigurationError,
    ForbiddenOriginError,
    NotImplementedFeatureError,
    StackError,
)
from local_llm_stack.runtime import GatewayRuntime

_ALLOWED_ROLES = frozenset({"system", "user", "assistant"})
_LOOPBACK_HOSTNAMES = frozenset({"127.0.0.1", "localhost", "::1", "[::1]"})


def _extract_hostname(host_header: str) -> str:
    raw = host_header.strip().lower()
    if raw.startswith("["):
        end = raw.find("]")
        return raw[: end + 1] if end != -1 else raw
    if raw.count(":") == 1:
        return raw.split(":", 1)[0]
    return raw


def _validate_host_header(host_header: str | None) -> None:
    if not host_header:
        raise ForbiddenOriginError("Missing Host header.")
    hostname = _extract_hostname(host_header)
    if hostname not in _LOOPBACK_HOSTNAMES:
        raise ForbiddenOriginError(f"Host '{hostname}' is not allowed on localhost gateway.")


def _validate_origin_header(origin_header: str | None, allowed_origins: frozenset[str]) -> str | None:
    if origin_header is None:
        return None
    normalized = origin_header.strip()
    if normalized not in allowed_origins:
        raise ForbiddenOriginError(f"Origin '{normalized}' is not in the allowlist.")
    return normalized


def _verify_bearer_token(auth_header: str | None, auth_token_env: str | None) -> None:
    if auth_token_env is None:
        return
    expected = os.environ.get(auth_token_env)
    if not expected:
        raise AuthenticationError(f"Auth token env var '{auth_token_env}' is not set.")
    if not auth_header or not auth_header.startswith("Bearer "):
        raise AuthenticationError("Missing Bearer authorization header.")
    provided = auth_header[7:]
    if not hmac.compare_digest(provided, expected):
        raise AuthenticationError("Invalid Bearer token.")


def _parse_chat_request(payload: Any) -> GenerationRequest:
    if not isinstance(payload, dict):
        raise ConfigurationError("Request body must be a JSON object.")
    model = payload.get("model")
    if not isinstance(model, str) or not model:
        raise ConfigurationError("Field 'model' must be a non-empty string.", param="model")
    raw_messages = payload.get("messages")
    if not isinstance(raw_messages, list) or not raw_messages:
        raise ConfigurationError("Field 'messages' must be a non-empty array.", param="messages")

    messages: list[ChatMessage] = []
    for item in raw_messages:
        if not isinstance(item, dict):
            raise ConfigurationError("Each message must be an object.", param="messages")
        role = item.get("role")
        content = item.get("content")
        if role not in _ALLOWED_ROLES or not isinstance(content, str):
            raise ConfigurationError(
                "Each message requires role in {system,user,assistant} and string content.",
                param="messages",
            )
        messages.append(ChatMessage(role=role, content=content))

    max_tokens_raw = payload.get("max_tokens", 256)
    if isinstance(max_tokens_raw, bool) or not isinstance(max_tokens_raw, int) or max_tokens_raw < 1:
        raise ConfigurationError("Field 'max_tokens' must be an integer >= 1.", param="max_tokens")

    temperature_raw = payload.get("temperature", 0.2)
    if isinstance(temperature_raw, bool) or not isinstance(temperature_raw, (int, float)):
        raise ConfigurationError("Field 'temperature' must be a number.", param="temperature")
    temperature = float(temperature_raw)
    if not (0.0 <= temperature <= 2.0):
        raise ConfigurationError("Field 'temperature' must be in range 0.0..2.0.", param="temperature")

    stream = payload.get("stream", False)
    if not isinstance(stream, bool):
        raise ConfigurationError("Field 'stream' must be a boolean.", param="stream")
    if stream:
        raise NotImplementedFeatureError("Streaming responses are not yet enabled.", code="ERR-CAP-001")

    json_schema: dict[str, Any] | None = None
    response_format = payload.get("response_format")
    if response_format is not None:
        if not isinstance(response_format, dict):
            raise ConfigurationError("Field 'response_format' must be an object.", param="response_format")
        if response_format.get("type") == "json_schema":
            wrapper = response_format.get("json_schema")
            schema = wrapper.get("schema") if isinstance(wrapper, dict) else None
            if not isinstance(schema, dict):
                raise ConfigurationError(
                    "response_format.json_schema.schema must be an object.",
                    param="response_format",
                )
            json_schema = schema

    cache_prefix = payload.get("cache_prefix", False)
    if not isinstance(cache_prefix, bool):
        raise ConfigurationError("Field 'cache_prefix' must be a boolean.", param="cache_prefix")

    kv_cache_quant = payload.get("kv_cache_quant")
    if kv_cache_quant is not None and not isinstance(kv_cache_quant, str):
        raise ConfigurationError("Field 'kv_cache_quant' must be a string or null.", param="kv_cache_quant")

    return GenerationRequest(
        model=model,
        messages=messages,
        max_tokens=max_tokens_raw,
        temperature=temperature,
        json_schema=json_schema,
        cache_prefix=cache_prefix,
        kv_cache_quant=kv_cache_quant,
    )


class GatewayHTTPServer(ThreadingHTTPServer):
    """Threading HTTP server bound strictly to loopback interfaces."""

    allow_reuse_address = True

    def __init__(
        self,
        runtime: GatewayRuntime,
        *,
        host: str | None = None,
        port: int | None = None,
        allowed_origins: Iterable[str] = (),
        max_body_bytes: int = 1_048_576,
    ) -> None:
        bind_host = host if host is not None else runtime.profile.bind_host
        bind_port = port if port is not None else runtime.profile.bind_port
        if bind_host not in {"127.0.0.1", "::1"}:
            raise ConfigurationError(
                "Gateway must bind to loopback only ('127.0.0.1' or '::1').",
                param="bind_host",
            )
        self.runtime = runtime
        self.allowed_origins = frozenset(allowed_origins)
        self.max_body_bytes = max_body_bytes
        super().__init__((bind_host, bind_port), _GatewayRequestHandler)


class _GatewayRequestHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        return

    def _gateway_server(self) -> GatewayHTTPServer:
        assert isinstance(self.server, GatewayHTTPServer)
        return self.server

    def _resolve_request_id(self) -> str:
        header_val = self.headers.get("X-Request-Id")
        if header_val:
            try:
                return str(uuid.UUID(header_val.strip()))
            except ValueError:
                pass
        return str(uuid.uuid4())

    def _send_json(
        self,
        status: int,
        body: dict[str, Any],
        *,
        request_id: str,
        cors_origin: str | None = None,
    ) -> None:
        raw = json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("X-Request-Id", request_id)
        if cors_origin is not None:
            self.send_header("Access-Control-Allow-Origin", cors_origin)
        self.end_headers()
        self.wfile.write(raw)

    def _send_error(
        self,
        error: StackError,
        *,
        request_id: str,
        cors_origin: str | None = None,
    ) -> None:
        self._send_json(
            error.http_status,
            {
                "error": {
                    "message": error.message,
                    "type": error.error_type,
                    "code": error.code,
                    "param": error.param,
                    "retryable": error.retryable,
                    "request_id": request_id,
                }
            },
            request_id=request_id,
            cors_origin=cors_origin,
        )

    def _read_json_body(self, max_body_bytes: int) -> Any:
        length_raw = self.headers.get("Content-Length")
        if length_raw is None:
            raise ConfigurationError("Missing Content-Length header.")
        try:
            length = int(length_raw)
        except ValueError as exc:
            raise ConfigurationError("Invalid Content-Length header.") from exc
        if length < 0 or length > max_body_bytes:
            raise ConfigurationError(f"Request body exceeds limit ({max_body_bytes} bytes).")
        raw = self.rfile.read(length)
        try:
            return json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ConfigurationError("Invalid UTF-8 JSON body.") from exc

    def _check_security(self) -> str | None:
        srv = self._gateway_server()
        _validate_host_header(self.headers.get("Host"))
        cors_origin = _validate_origin_header(self.headers.get("Origin"), srv.allowed_origins)
        _verify_bearer_token(self.headers.get("Authorization"), srv.runtime.profile.auth_token_env)
        return cors_origin

    def do_GET(self) -> None:  # noqa: N802
        request_id = self._resolve_request_id()
        cors_origin: str | None = None
        srv = self._gateway_server()
        try:
            cors_origin = self._check_security()
            path = self.path.split("?", 1)[0]
            if path == "/health":
                self._send_json(200, srv.runtime.health_payload(), request_id=request_id, cors_origin=cors_origin)
            elif path == "/metrics":
                self._send_json(200, srv.runtime.observer.summary(), request_id=request_id, cors_origin=cors_origin)
            elif path == "/capabilities":
                self._send_json(
                    200,
                    srv.runtime.capabilities_payload(),
                    request_id=request_id,
                    cors_origin=cors_origin,
                )
            elif path == "/v1/models":
                self._send_json(200, srv.runtime.models_payload(), request_id=request_id, cors_origin=cors_origin)
            else:
                raise ConfigurationError(f"Unknown endpoint: {path}")
        except StackError as exc:
            self._send_error(exc, request_id=request_id, cors_origin=cors_origin)

    def do_POST(self) -> None:  # noqa: N802
        request_id = self._resolve_request_id()
        cors_origin: str | None = None
        srv = self._gateway_server()
        try:
            cors_origin = self._check_security()
            path = self.path.split("?", 1)[0]
            if path == "/v1/embeddings":
                raise NotImplementedFeatureError(
                    "Embeddings endpoint is reserved as a Phase 1 stub (planned for Phase 2)."
                )
            if path != "/v1/chat/completions":
                raise ConfigurationError(f"Unknown endpoint: {path}")

            body = self._read_json_body(srv.max_body_bytes)
            req = _parse_chat_request(body)
            cancel_event = threading.Event()
            resp = srv.runtime.generate(req, request_id=request_id, cancel_event=cancel_event)
            result = resp.result
            self._send_json(
                200,
                {
                    "id": resp.request_id,
                    "object": "chat.completion",
                    "created": int(time.time()),
                    "model": result.model,
                    "choices": [
                        {
                            "index": 0,
                            "message": {"role": "assistant", "content": result.content},
                            "finish_reason": result.finish_reason,
                        }
                    ],
                    "usage": {
                        "prompt_tokens": result.prompt_tokens,
                        "completion_tokens": result.completion_tokens,
                        "total_tokens": result.prompt_tokens + result.completion_tokens,
                    },
                    "x_lls": {
                        "backend": srv.runtime.adapter.capabilities().backend,
                        "prefix_cache_hit": result.prefix_cache_hit,
                        "ttft_ms": result.ttft_ms,
                        "decode_tok_s": result.decode_tok_s,
                        "degraded_actions": list(resp.degraded_actions),
                    },
                },
                request_id=resp.request_id,
                cors_origin=cors_origin,
            )
        except StackError as exc:
            self._send_error(exc, request_id=request_id, cors_origin=cors_origin)
