"""API key auth + lightweight per-key rate limiting."""
from __future__ import annotations

import hmac
import secrets
import time
from collections import defaultdict, deque
from typing import Optional

from fastapi import Header, HTTPException, Query, Request

from .config import settings

GENERATED_KEY: str | None = None


def _keys() -> list[str]:
    if settings.api_keys:
        return settings.api_keys
    global GENERATED_KEY
    if GENERATED_KEY is None:
        GENERATED_KEY = secrets.token_urlsafe(24)
        print(f"[felixdl] FELIX_API_KEYS not set - generated key for this run: {GENERATED_KEY}", flush=True)
    return [GENERATED_KEY]


def all_keys() -> list[str]:
    return _keys()


def _match(candidate: str | None) -> Optional[str]:
    if not candidate:
        return None
    for k in _keys():
        if hmac.compare_digest(candidate, k):
            return k
    return None


def match_key(candidate: str | None) -> Optional[str]:
    """Return a configured key only when the candidate matches."""
    return _match(candidate)


_hits: dict[str, deque[float]] = defaultdict(deque)


def _rate_limited(key: str) -> bool:
    limit = settings.rate_limit_per_min
    if limit <= 0:
        return False
    now = time.time()
    if len(_hits) > 1024:  # keep the counter map from growing with dead keys
        for stale in [k for k, b in _hits.items() if not b or now - b[-1] > 120]:
            _hits.pop(stale, None)
    bucket = _hits[key]
    while bucket and now - bucket[0] > 60:
        bucket.popleft()
    if len(bucket) >= limit:
        return True
    bucket.append(now)
    return False


async def require_key(
    request: Request,
    x_api_key: Optional[str] = Header(default=None, alias="X-API-Key"),
    api_key: Optional[str] = Query(default=None, alias="api_key"),
    key: Optional[str] = Query(default=None, alias="key"),
) -> str:
    """Auth for metadata endpoints (rate limited)."""
    candidate = x_api_key
    if not candidate and settings.allow_query_key:
        candidate = api_key or key
    if not candidate:
        auth = request.headers.get("authorization", "")
        if auth.lower().startswith("bearer "):
            candidate = auth[7:].strip()
    if not candidate:
        candidate = request.cookies.get("felix_api_key")
    matched = _match(candidate)
    if not matched:
        raise HTTPException(status_code=401, detail="invalid or missing API key")
    if _rate_limited(matched):
        raise HTTPException(status_code=429, detail="rate limit exceeded, retry in a minute")
    return matched


async def require_key_stream(
    request: Request,
    x_api_key: Optional[str] = Header(default=None, alias="X-API-Key"),
    api_key: Optional[str] = Query(default=None, alias="api_key"),
    key: Optional[str] = Query(default=None, alias="key"),
) -> str:
    """Auth for byte endpoints: no per-minute cap (a 2h film is one request)."""
    candidate = x_api_key
    if not candidate and settings.allow_query_key:
        candidate = api_key or key
    if not candidate:
        auth = request.headers.get("authorization", "")
        if auth.lower().startswith("bearer "):
            candidate = auth[7:].strip()
    if not candidate:
        candidate = request.cookies.get("felix_api_key")
    matched = _match(candidate)
    if not matched:
        raise HTTPException(status_code=401, detail="invalid or missing API key")
    return matched
