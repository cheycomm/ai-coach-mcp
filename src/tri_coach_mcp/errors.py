from typing import Any, Dict, List

from pydantic import ValidationError


def structured_error(exc: Exception) -> Dict[str, Any]:
    if isinstance(exc, ValidationError):
        errs = []
        for e in exc.errors():
            loc = e.get("loc", [])
            path = ".".join(str(p) for p in loc)
            errs.append({"path": path, "message": e.get("msg", "validation error")})
        return {"status": "error", "errors": errs}
    return {"status": "error", "errors": [{"path": "", "message": str(exc)}]}

