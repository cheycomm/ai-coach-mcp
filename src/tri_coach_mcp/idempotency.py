import hashlib
import json
from typing import Any, Optional


def canonical_json(data: Any) -> str:
    """Return a deterministic JSON string for hashing."""
    return json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def derive_key(prefix: str, payload: Any, explicit: Optional[str] = None) -> str:
    if explicit:
        return explicit
    h = hashlib.sha256(canonical_json(payload).encode("utf-8")).hexdigest()
    return f"{prefix}:{h}"

