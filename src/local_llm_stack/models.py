"""Model manifest loader and streaming SHA256 verifier (LLS-DS-001)."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Mapping

from local_llm_stack.config import ModelEntry
from local_llm_stack.errors import ConfigurationError

_HASH_CHUNK_BYTES = 1024 * 1024


def compute_sha256(path: Path) -> str:
    """Compute lowercase hex SHA256 digest using bounded memory."""
    digest = hashlib.sha256()
    with path.open("rb") as fp:
        while True:
            chunk = fp.read(_HASH_CHUNK_BYTES)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def load_model_manifest(path: Path) -> dict[str, ModelEntry]:
    """Load and validate models/manifest.json into a model_id mapping."""
    raw = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(raw, Mapping) and isinstance(raw.get("models"), list):
        items = raw["models"]
    elif isinstance(raw, list):
        items = raw
    else:
        raise ConfigurationError("Model manifest must be a list or an object with a 'models' list.")

    entries: dict[str, ModelEntry] = {}
    for item in items:
        if not isinstance(item, Mapping):
            raise ConfigurationError("Each model manifest entry must be an object.")
        entry = ModelEntry.from_mapping(item)
        if entry.model_id in entries:
            raise ConfigurationError(f"Duplicate model_id '{entry.model_id}' in manifest.", param="model_id")
        entries[entry.model_id] = entry
    return entries


def verify_model_file(entry: ModelEntry, models_dir: Path) -> Path:
    """Resolve model path safely inside models_dir and verify SHA256 digest."""
    base = models_dir.resolve()
    target = (base / entry.local_path).resolve()
    try:
        target.relative_to(base)
    except ValueError as exc:
        raise ConfigurationError(
            f"Model path '{entry.local_path}' escapes models_dir.",
            param="local_path",
        ) from exc

    if not target.is_file():
        raise ConfigurationError(
            f"Model file not found: '{entry.local_path}'.",
            param="local_path",
        )
    actual = compute_sha256(target)
    if actual != entry.sha256:
        raise ConfigurationError(
            f"SHA256 mismatch for model '{entry.model_id}': expected {entry.sha256}, got {actual}.",
            param="sha256",
        )
    return target
