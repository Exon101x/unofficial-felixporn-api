"""Runtime configuration, all from environment variables."""
from __future__ import annotations

import os

DEFAULT_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


def _int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, "") or default)
    except ValueError:
        return default


def _float(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, "") or default)
    except ValueError:
        return default


def _bool(name: str, default: bool) -> bool:
    value = os.environ.get(name)
    if value is None or not value.strip():
        return default
    return value.strip().lower() not in {"0", "false", "no", "off"}


def _positive_int(name: str, default: int) -> int:
    value = _int(name, default)
    if value < 1:
        raise ValueError(f"{name} must be at least 1")
    return value


def _non_negative_int(name: str, default: int) -> int:
    value = _int(name, default)
    if value < 0:
        raise ValueError(f"{name} must be zero or a positive integer")
    return value


class Settings:
    # upstream
    base_url: str = os.environ.get("FELIX_BASE_URL", "https://www.felixporn.com").rstrip("/")
    user_agent: str = os.environ.get("FELIX_USER_AGENT", DEFAULT_UA)
    outbound_proxy: str | None = os.environ.get("FELIX_PROXY") or None

    # auth: comma separated list. Empty => one key is generated at boot and logged.
    api_keys: list[str] = [k.strip() for k in os.environ.get("FELIX_API_KEYS", "").split(",") if k.strip()]
    admin_key: str | None = os.environ.get("FELIX_ADMIN_KEY") or None
    database_path: str = os.environ.get("FELIX_DATABASE_PATH", "felixdl.sqlite3")

    # public base for absolute URLs in JSON (e.g. https://api.example.com)
    public_base_url: str = os.environ.get("FELIX_PUBLIC_BASE_URL", "").rstrip("/")

    # caching
    resolve_ttl: int = _non_negative_int("FELIX_RESOLVE_TTL", 900)  # fallback TTL when upstream gives none
    max_cache_entries: int = _non_negative_int("FELIX_MAX_CACHE", 2000)

    # limits
    rate_limit_per_min: int = _non_negative_int("FELIX_RATE_LIMIT", 120)  # per API key, metadata endpoints
    max_streams: int = _positive_int("FELIX_MAX_STREAMS", 32)  # concurrent byte pipes
    max_batch: int = _positive_int("FELIX_MAX_BATCH", 20)

    # timeouts
    connect_timeout: float = _float("FELIX_CONNECT_TIMEOUT", 20.0)
    read_timeout: float = _float("FELIX_READ_TIMEOUT", 120.0)

    # allow ?key= in the query string (handy for browser / download managers)
    allow_query_key: bool = _bool("FELIX_ALLOW_QUERY_KEY", True)


settings = Settings()
