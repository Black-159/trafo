import secrets
from typing import Annotated

from fastapi import Depends, HTTPException
from fastapi.security import APIKeyHeader

from app.core.config import get_settings

api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


def matches(given: str | None, expected: str) -> bool:
    # Bytes, because compare_digest rejects non-ASCII str.
    return given is not None and secrets.compare_digest(given.encode(), expected.encode())


def require_api_key(key: Annotated[str | None, Depends(api_key_header)]) -> None:
    if not matches(key, get_settings().api_key):
        raise HTTPException(status_code=401, detail="Missing or wrong API key")


RequireApiKey = Depends(require_api_key)
