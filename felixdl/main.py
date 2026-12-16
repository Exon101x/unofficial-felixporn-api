"""felixporn downloader API - FastAPI app.

Endpoints
  GET  /healthz                       no auth
  GET  /api/resolve?url=...           metadata + quality list (+ proxy & direct links)
  POST /api/resolve/batch             up to FELIX_MAX_BATCH urls at once
  GET  /api/browse?page=&q=           latest videos / search
  GET  /api/stream/<id>-<q>.mp4       byte pipe, Range aware (inline)
  GET  /api/download/<id>-<q>.mp4     same, as attachment
"""
from __future__ import annotations

import asyncio
import logging
import re
import secrets
import sqlite3
import time
import urllib.parse
from contextlib import asynccontextmanager
from datetime import date
from typing import Any, AsyncIterator, Literal

import httpx
from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response, StreamingResponse
from starlette.background import BackgroundTask

from .cache import TTLCache
from .config import settings
from .resolver import NotFound, Resolver, UpstreamError, VideoInfo, _normalise_target
from . import storage
from .security import (
    all_keys,
    key_owner,
    match_key,
    require_admin_key,
    require_key,
    require_key_stream,
)
from .web import UI_HTML

resolver = Resolver()
cache = TTLCache(settings.max_cache_entries)
_started_at = time.time()
_metrics: dict[str, dict[str, Any]] = {}


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    log = logging.getLogger("uvicorn.error")
    for message in proxy_warnings():
        log.warning(message)
    problem = await proxy_reachable()
    if problem:
        log.warning(problem)
    yield
    await resolver.aclose()


app = FastAPI(
    title="FelixPorn Downloader API",
    version="1.0.0",
    description=(
        "Resolve felixporn videos to CDN links and stream/download them through a proxy. "
        "Send your key as `X-API-Key` header, or `?key=` for browser/download-manager use."
    ),
    lifespan=lifespan,
)


@app.middleware("http")
async def collect_metrics(request: Request, call_next):
    status_code = 500
    started = time.perf_counter()
    try:
        response = await call_next(request)
        status_code = response.status_code
        return response
    finally:
        path = request.url.path
        if path.startswith("/api/") and not path.startswith("/api/admin/") and path != "/api/metrics":
            route = request.scope.get("route")
            label = getattr(route, "path", None) or "<unmatched>"
            entry = _metrics.setdefault(label, {"requests": 0, "statuses": {}, "total_ms": 0.0})
            entry["requests"] += 1
            entry["statuses"][str(status_code)] = entry["statuses"].get(str(status_code), 0) + 1
            entry["total_ms"] += (time.perf_counter() - started) * 1000


@app.exception_handler(httpx.ProxyError)
async def _proxy_error(request: Request, exc: httpx.ProxyError) -> JSONResponse:
    return JSONResponse(
        status_code=502,
        content={"detail": f"outbound proxy error: {exc}. Check FELIX_PROXY and its credentials."},
    )


@app.exception_handler(httpx.HTTPError)
async def _upstream_network_error(request: Request, exc: httpx.HTTPError) -> JSONResponse:
    return JSONResponse(status_code=502, content={"detail": f"upstream network error: {exc}"})

_stream_sem = asyncio.Semaphore(settings.max_streams)

IDENT_RE = re.compile(r"^(?P<id>\d+)(?:-(?P<q>\d{3,4}))?(?:\.mp4)?$")

STREAM_HEADERS = (
    "content-type",
    "content-length",
    "content-range",
    "accept-ranges",
    "last-modified",
    "etag",
    "x-delivery-type",
)


def _cache_ttl(info: VideoInfo) -> float | None:
    expiries = [q.expires_at for q in info.qualities if q.expires_at is not None]
    if not expiries:
        return float(settings.resolve_ttl)
    remaining = min(expiries) - time.time()
    # keep a safety margin so we never hand out a link that dies mid-stream
    if remaining <= 600:
        return None
    # never cache past the CDN expiry; FELIX_RESOLVE_TTL above 6h is honoured
    cap = max(float(settings.resolve_ttl), 6 * 3600)
    return min(remaining - 600.0, cap)


# one resolve per video at a time: parallel callers wait instead of refetching
_resolve_locks: dict[str, asyncio.Lock] = {}
_resolve_locks_guard = asyncio.Lock()


async def _resolve_lock(key: str) -> asyncio.Lock:
    async with _resolve_locks_guard:
        if len(_resolve_locks) > 512:
            for dead in [k for k, lock in _resolve_locks.items() if not lock.locked()]:
                _resolve_locks.pop(dead, None)
        lock = _resolve_locks.get(key)
        if lock is None:
            lock = _resolve_locks[key] = asyncio.Lock()
        return lock


async def _cache_lookup(target: str, key: str) -> VideoInfo | None:
    # a numeric id is cached under id:<n> when the video was resolved by slug,
    # so a stream request does not trigger a second full resolve
    probe = [f"id:{target.strip()}"] if target.strip().isdigit() else []
    for probe_key in [*probe, key]:
        hit = await cache.get(probe_key)
        if hit is not None:
            return hit
    return None


async def get_info(target: str, *, force: bool = False) -> VideoInfo:
    key = "v:" + _normalise_target(target)
    if not force:
        hit = await _cache_lookup(target, key)
        if hit is not None:
            return hit

    lock = await _resolve_lock(key)
    async with lock:
        # a caller that waited here may find the result already cached
        if not force:
            hit = await _cache_lookup(target, key)
            if hit is not None:
                return hit
        info = await resolver.resolve(target)
        ttl = _cache_ttl(info)
        cache_keys = [key, f"id:{info.id}"]
        if info.slug:
            cache_keys.append(f"v:/video/{info.slug}/")
        if ttl is None:
            await asyncio.gather(*(cache.drop(cache_key) for cache_key in cache_keys))
        else:
            await asyncio.gather(*(cache.set(cache_key, info, ttl) for cache_key in cache_keys))
        return info


_HOST_RE = re.compile(r"^[A-Za-z0-9.\-:]+(?:\[[0-9A-Fa-f:]+\])?$")


def _public_base(request: Request) -> str:
    if settings.public_base_url:
        return settings.public_base_url
    proto = (request.headers.get("x-forwarded-proto") or request.url.scheme).lower()
    if proto not in ("http", "https"):
        proto = request.url.scheme
    host = request.headers.get("host") or request.url.netloc
    # a spoofed Host header must not become part of the links we hand out
    if not _HOST_RE.match(host):
        host = request.url.netloc
    return f"{proto}://{host}"


def _safe_filename(name: str, fallback: str) -> str:
    name = re.sub(r"[^\w\s\-.()\[\]]+", "", name, flags=re.UNICODE).strip()
    name = re.sub(r"\s+", "_", name)
    return (name or fallback)[:120]


# meta routes


@app.get("/", include_in_schema=False)
async def root() -> dict[str, Any]:
    return {
        "name": "FelixPorn Downloader API",
        "version": app.version,
        "docs": "/docs",
        "health": "/healthz",
        "endpoints": [
            "GET /api/resolve?url=<video page | slug | id>",
            "POST /api/resolve/batch {urls:[...]}",
            "GET /api/browse?page=1&q=optional&category=&tag=",
            "GET/POST /api/playlists",
            "GET/POST/DELETE /api/favorites",
            "GET /api/metrics  (admin)",
            "GET /api/stream/<id>-<quality>.mp4  (Range supported)",
            "GET /api/download/<id>-<quality>.mp4",
            "GET /ui  (browser interface)",
        ],
        "auth": "X-API-Key header, or ?key= / ?api_key= query, or Authorization: Bearer",
    }


@app.get("/ui", include_in_schema=False, response_class=HTMLResponse)
async def browser_ui() -> HTMLResponse:
    return HTMLResponse(UI_HTML)


@app.get("/ui/session", include_in_schema=False)
async def browser_session(_key: str = Depends(require_key_stream)) -> dict[str, bool]:
    return {"ok": True}


@app.post("/ui/session", include_in_schema=False)
async def create_browser_session(
    request: Request,
    payload: dict[str, str],
) -> JSONResponse:
    matched = match_key(payload.get("api_key"))
    if not matched:
        raise HTTPException(status_code=401, detail="invalid or missing API key")
    response = JSONResponse({"ok": True})
    response.set_cookie(
        "felix_api_key",
        matched,
        httponly=True,
        secure=request.url.scheme == "https",
        samesite="strict",
        path="/",
    )
    return response


@app.delete("/ui/session", include_in_schema=False, response_model=None)
async def delete_browser_session(request: Request) -> Response:
    response = Response(status_code=204)
    response.delete_cookie(
        "felix_api_key",
        path="/",
        httponly=True,
        secure=request.url.scheme == "https",
        samesite="strict",
    )
    return response


@app.get("/healthz", include_in_schema=False)
async def healthz() -> dict[str, Any]:
    return {
        "status": "ok",
        "cache_entries": await cache.size(),
        "keys": len(all_keys()) + storage.managed_key_count(),
    }


@app.get("/api/metrics", summary="Request metrics (admin only)")
async def api_metrics(_admin: None = Depends(require_admin_key)) -> dict[str, Any]:
    return {
        "uptime_seconds": int(time.time() - _started_at),
        "routes": {
            route: {
                **values,
                "average_ms": round(values["total_ms"] / values["requests"], 2),
                "total_ms": round(values["total_ms"], 2),
            }
            for route, values in sorted(_metrics.items())
        },
    }


@app.get("/api/admin/keys", summary="List managed API keys")
async def api_list_keys(_admin: None = Depends(require_admin_key)) -> dict[str, Any]:
    return {"keys": storage.list_managed_keys()}


@app.post("/api/admin/keys", summary="Create a managed API key", status_code=201)
async def api_create_key(
    payload: dict[str, Any],
    _admin: None = Depends(require_admin_key),
) -> dict[str, Any]:
    name = str(payload.get("name", "")).strip()
    if not name or len(name) > 64 or not re.fullmatch(r"[A-Za-z0-9 _.-]+", name):
        raise HTTPException(status_code=400, detail="name must be 1-64 letters, digits, spaces, dots, _ or -")
    rate_limit = payload.get("rate_limit", settings.rate_limit_per_min)
    if isinstance(rate_limit, bool) or not isinstance(rate_limit, int) or rate_limit < 0:
        raise HTTPException(status_code=400, detail="rate_limit must be a non-negative integer")
    secret = "fx_" + secrets.token_urlsafe(32)
    try:
        metadata = storage.create_managed_key(name, secret, rate_limit)
    except sqlite3.IntegrityError as exc:
        raise HTTPException(status_code=409, detail="a key with that name already exists") from exc
    return {"ok": True, **metadata, "key": secret}


@app.delete("/api/admin/keys/{name}", summary="Revoke a managed API key")
async def api_delete_key(
    name: str,
    _admin: None = Depends(require_admin_key),
) -> dict[str, bool]:
    if not storage.delete_managed_key(name):
        raise HTTPException(status_code=404, detail="managed API key not found")
    return {"ok": True}


@app.get("/api/playlists", summary="List this API key's playlists")
async def api_list_playlists(key: str = Depends(require_key)) -> dict[str, Any]:
    return {"playlists": storage.list_playlists(key_owner(key))}


@app.post("/api/playlists", summary="Create a playlist", status_code=201)
async def api_create_playlist(
    payload: dict[str, Any],
    key: str = Depends(require_key),
) -> dict[str, Any]:
    name = str(payload.get("name", "")).strip()
    if not name or len(name) > 64:
        raise HTTPException(status_code=400, detail="name must be 1-64 characters")
    if name.casefold() == "favorites":
        raise HTTPException(status_code=400, detail="'Favorites' is a reserved playlist name")
    try:
        playlist = storage.create_playlist(key_owner(key), name)
    except sqlite3.IntegrityError as exc:
        raise HTTPException(status_code=409, detail="a playlist with that name already exists") from exc
    return {"ok": True, **playlist}


@app.get("/api/playlists/{playlist_id}", summary="Get a playlist and its videos")
async def api_get_playlist(
    playlist_id: str,
    key: str = Depends(require_key),
) -> dict[str, Any]:
    result = storage.playlist(key_owner(key), playlist_id)
    if result is None:
        raise HTTPException(status_code=404, detail="playlist not found")
    return result


@app.delete("/api/playlists/{playlist_id}", summary="Delete a playlist")
async def api_delete_playlist(
    playlist_id: str,
    key: str = Depends(require_key),
) -> dict[str, bool]:
    if not storage.delete_playlist(key_owner(key), playlist_id):
        raise HTTPException(status_code=404, detail="playlist not found or is protected")
    return {"ok": True}


@app.post("/api/playlists/{playlist_id}/items", summary="Add a video to a playlist")
async def api_add_playlist_item(
    playlist_id: str,
    request: Request,
    payload: dict[str, Any],
    key: str = Depends(require_key),
) -> dict[str, Any]:
    target = payload.get("target")
    if not isinstance(target, str) or not target.strip():
        raise HTTPException(status_code=400, detail="body must include a non-empty target")
    owner = key_owner(key)
    if storage.playlist(owner, playlist_id) is None:
        raise HTTPException(status_code=404, detail="playlist not found")
    try:
        info = await get_info(target)
    except NotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except UpstreamError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    if not storage.add_playlist_item(owner, playlist_id, info.to_dict(_public_base(request))):
        raise HTTPException(status_code=404, detail="playlist not found")
    return {"ok": True, "id": info.id, "title": info.title}


@app.delete("/api/playlists/{playlist_id}/items/{video_id}", summary="Remove a video from a playlist")
async def api_remove_playlist_item(
    playlist_id: str,
    video_id: str,
    key: str = Depends(require_key),
) -> dict[str, bool]:
    if not storage.remove_playlist_item(key_owner(key), playlist_id, video_id):
        raise HTTPException(status_code=404, detail="playlist not found")
    return {"ok": True}


@app.get("/api/favorites", summary="List favorites")
async def api_favorites(key: str = Depends(require_key)) -> dict[str, Any]:
    owner = key_owner(key)
    favorites = storage.get_or_create_favorites(owner)
    return storage.playlist(owner, favorites["id"]) or {**favorites, "items": []}


@app.post("/api/favorites", summary="Add a video to favorites")
async def api_add_favorite(
    request: Request,
    payload: dict[str, Any],
    key: str = Depends(require_key),
) -> dict[str, Any]:
    target = payload.get("target")
    if not isinstance(target, str) or not target.strip():
        raise HTTPException(status_code=400, detail="body must include a non-empty target")
    try:
        info = await get_info(target)
    except NotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except UpstreamError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    owner = key_owner(key)
    favorites = storage.get_or_create_favorites(owner)
    storage.add_playlist_item(owner, favorites["id"], info.to_dict(_public_base(request)))
    return {"ok": True, "id": info.id, "title": info.title}


@app.delete("/api/favorites/{video_id}", summary="Remove a video from favorites")
async def api_remove_favorite(
    video_id: str,
    key: str = Depends(require_key),
) -> dict[str, bool]:
    owner = key_owner(key)
    favorites = storage.get_or_create_favorites(owner)
    storage.remove_playlist_item(owner, favorites["id"], video_id)
    return {"ok": True}


@app.get("/api/resolve", summary="Resolve a video page to CDN links + proxy links")
async def api_resolve(
    request: Request,
    url: str = Query(..., description="page URL, /video/slug/, slug, or numeric id"),
    _key: str = Depends(require_key),
) -> JSONResponse:
    try:
        info = await get_info(url)
    except NotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except UpstreamError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    return JSONResponse({"ok": True, **info.to_dict(_public_base(request))})


@app.post("/api/resolve/batch", summary="Resolve several videos in parallel")
async def api_resolve_batch(
    request: Request,
    payload: dict[str, Any],
    _key: str = Depends(require_key),
) -> JSONResponse:
    urls = payload.get("urls")
    if not isinstance(urls, list) or not urls:
        raise HTTPException(status_code=400, detail="body must be {\"urls\": [\"...\"]}")
    if any(not isinstance(url, str) or not url.strip() for url in urls):
        raise HTTPException(status_code=400, detail="each URL must be a non-empty string")
    if len(urls) > settings.max_batch:
        raise HTTPException(
            status_code=413,
            detail=f"batch contains {len(urls)} URLs; maximum is {settings.max_batch}",
        )
    base = _public_base(request)
    gate = asyncio.Semaphore(5)

    async def one(u: str) -> dict[str, Any]:
        async with gate:
            try:
                info = await get_info(str(u))
                return {"url": u, "ok": True, **info.to_dict(base)}
            except (NotFound, UpstreamError) as exc:
                return {"url": u, "ok": False, "error": str(exc)}
            except Exception as exc:  # noqa: BLE001 - report, don't kill the batch
                return {"url": u, "ok": False, "error": f"{type(exc).__name__}: {exc}"}

    results = await asyncio.gather(*(one(u) for u in urls))
    return JSONResponse({"ok": True, "count": len(results), "results": results})


@app.get("/api/browse", summary="Latest videos or a search")
async def api_browse(
    page: int = Query(1, ge=1, le=50),
    q: str | None = Query(None, description="search term"),
    category: str | None = Query(None, max_length=80),
    tag: str | None = Query(None, max_length=80),
    duration_min: int | None = Query(None, ge=0),
    duration_max: int | None = Query(None, ge=0),
    uploaded_after: date | None = Query(None),
    uploaded_before: date | None = Query(None),
    sort: Literal["newest", "oldest", "title", "duration"] = Query("newest"),
    limit: int = Query(20, ge=1, le=50),
    _key: str = Depends(require_key),
) -> JSONResponse:
    if duration_min is not None and duration_max is not None and duration_min > duration_max:
        raise HTTPException(status_code=400, detail="duration_min must not exceed duration_max")
    if uploaded_after is not None and uploaded_before is not None and uploaded_after > uploaded_before:
        raise HTTPException(status_code=400, detail="uploaded_after must not be later than uploaded_before")
    try:
        data = await resolver.browse(page=page, query=q)
    except NotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except UpstreamError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    items = data["items"]
    if category:
        wanted = category.casefold()
        items = [item for item in items if any(wanted == value.casefold() for value in item.get("categories", []))]
    if tag:
        wanted = tag.casefold()
        items = [item for item in items if any(wanted == value.casefold() for value in item.get("tags", []))]
    if duration_min is not None:
        items = [item for item in items if item.get("duration_seconds") is not None and item["duration_seconds"] >= duration_min]
    if duration_max is not None:
        items = [item for item in items if item.get("duration_seconds") is not None and item["duration_seconds"] <= duration_max]
    if uploaded_after is not None:
        items = [
            item for item in items
            if item.get("uploaded_at") and date.fromisoformat(item["uploaded_at"][:10]) >= uploaded_after
        ]
    if uploaded_before is not None:
        items = [
            item for item in items
            if item.get("uploaded_at") and date.fromisoformat(item["uploaded_at"][:10]) <= uploaded_before
        ]
    if sort == "oldest":
        items.sort(key=lambda item: item.get("uploaded_at") or "9999-12-31")
    elif sort == "title":
        items.sort(key=lambda item: item.get("title", "").casefold())
    elif sort == "duration":
        items.sort(
            key=lambda item: (
                item.get("duration_seconds") is None,
                item.get("duration_seconds") or 0,
            )
        )
    filtered_count = len(items)
    items = items[:limit]
    return JSONResponse(
        {
            "ok": True,
            **data,
            "count": filtered_count,
            "returned": len(items),
            "items": items,
            "limit": limit,
            "next_page": page + 1 if data["items"] and page < 50 else None,
        }
    )


# byte routes


def _parse_ident(ident: str) -> tuple[str, str | None]:
    m = IDENT_RE.match(ident)
    if not m:
        raise HTTPException(status_code=400, detail="expected <id>-<quality>.mp4, e.g. 5947-720.mp4")
    return m.group("id"), m.group("q")


async def _open_upstream(video_id: str, quality: str | None, range_header: str | None, head: bool) -> tuple[httpx.Response, VideoInfo]:
    """Resolve + open the CDN stream, retrying once with a fresh token."""
    last: Exception | None = None
    for attempt in (1, 2):
        info = await get_info(video_id, force=attempt > 1)
        q = info.pick(quality)
        if not q.cdn_url:
            last = UpstreamError("no CDN link for this quality")
            continue
        client = await resolver.client()
        headers = {
            "Accept": "*/*",
            "Accept-Encoding": "identity",
            "Referer": settings.base_url + "/",
        }
        if range_header:
            headers["Range"] = range_header
        req = client.build_request("HEAD" if head else "GET", q.cdn_url, headers=headers)
        resp = await client.send(req, stream=True, follow_redirects=True)
        # An unsatisfiable client Range is a valid response, not evidence that
        # the signed CDN link is stale.
        if resp.status_code == 416:
            return resp, info
        if resp.status_code >= 400:
            await resp.aclose()
            # a dead CDN link can answer 400/403/404/410: resolve once more and retry
            retryable = 400 <= resp.status_code < 500 and resp.status_code not in (401, 407, 429)
            if retryable and attempt == 1:
                last = UpstreamError(f"CDN rejected link (HTTP {resp.status_code})")
                continue
            raise UpstreamError(f"upstream returned HTTP {resp.status_code}")
        if resp.status_code not in (200, 206):
            await resp.aclose()
            raise UpstreamError(f"upstream returned HTTP {resp.status_code}")
        ctype = resp.headers.get("content-type", "").lower()
        if ctype and not (ctype.startswith("video/") or ctype.startswith("application/octet-stream")):
            await resp.aclose()
            # some CDNs answer a dead link with 200 + an HTML error page
            if attempt == 1:
                last = UpstreamError(f"CDN sent {ctype!r} instead of a video")
                continue
            raise UpstreamError(f"upstream sent {ctype!r} instead of a video")
        return resp, info
    raise UpstreamError(f"stream unavailable: {last}")


async def _pipe(ident: str, request: Request, quality_override: str | None, attachment: bool) -> Response:
    video_id, quality = _parse_ident(ident)
    quality = quality_override or quality
    head = request.method.upper() == "HEAD"
    range_header = request.headers.get("range")

    await _stream_sem.acquire()
    released = False

    def release_slot() -> None:
        """Give the stream slot back. Safe to call more than once."""
        nonlocal released
        if released:
            return
        released = True
        _stream_sem.release()

    try:
        upstream, info = await _open_upstream(video_id, quality, range_header, head)
    except NotFound as exc:
        release_slot()
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except UpstreamError as exc:
        release_slot()
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except BaseException:
        # also covers CancelledError when the client goes away mid-open
        release_slot()
        raise

    headers: dict[str, str] = {}
    for h in STREAM_HEADERS:
        v = upstream.headers.get(h)
        if v:
            headers[h] = v
    headers.setdefault("accept-ranges", "bytes")
    headers.setdefault("content-type", "video/mp4")
    filename = f"{_safe_filename(info.title, 'video')}-{info.id}-{quality or 'best'}.mp4"
    if attachment:
        headers["content-disposition"] = f'attachment; filename="{filename}"'
    else:
        headers["content-disposition"] = f'inline; filename="{filename}"'
    # a cached CDN link is valid for hours; let players resume cheaply.
    # `private` keeps a shared proxy from serving these bytes to another client.
    headers["cache-control"] = "private, max-age=3600"

    if head:
        try:
            await upstream.aclose()
        finally:
            release_slot()
        return Response(status_code=upstream.status_code, headers=headers)

    closed = False

    async def close_upstream() -> None:
        nonlocal closed
        if closed:
            return
        closed = True
        try:
            await upstream.aclose()
        finally:
            release_slot()

    async def body() -> AsyncIterator[bytes]:
        try:
            async for chunk in upstream.aiter_bytes(64 * 1024):
                yield chunk
        finally:
            await close_upstream()

    return StreamingResponse(
        body(),
        status_code=upstream.status_code,
        headers=headers,
        media_type=headers.get("content-type", "video/mp4"),
        # A body that never starts still needs its upstream response closed.
        background=BackgroundTask(close_upstream),
    )


@app.api_route("/api/stream/{ident}", methods=["GET", "HEAD"], summary="Proxy stream (Range aware)")
async def api_stream(
    ident: str,
    request: Request,
    quality: str | None = Query(None, description="override quality, e.g. 1080"),
    _key: str = Depends(require_key_stream),
) -> Response:
    return await _pipe(ident, request, quality, attachment=False)


@app.api_route("/api/download/{ident}", methods=["GET", "HEAD"], summary="Proxy download (attachment)")
async def api_download(
    ident: str,
    request: Request,
    quality: str | None = Query(None),
    _key: str = Depends(require_key_stream),
) -> Response:
    return await _pipe(ident, request, quality, attachment=True)


PROXY_TIMEOUT = 3.0


def proxy_warnings(raw: str | None = None) -> list[str]:
    """Check the shape of FELIX_PROXY without touching the network.

    Covers a bad scheme, a missing or invalid port, a missing host, and a rotating
    (non sticky) username. ok.ru links carry `srcIp=`, so a rotating exit IP mints a
    link that dies on the next request.
    """
    raw = settings.outbound_proxy if raw is None else raw
    if not raw:
        return []
    try:
        parts = urllib.parse.urlsplit(raw)
    except ValueError as exc:
        return [f"FELIX_PROXY is not a valid URL ({exc}). Continuing without a working proxy."]

    out: list[str] = []
    scheme = (parts.scheme or "").lower()
    if scheme not in ("http", "https"):
        out.append(
            f"FELIX_PROXY scheme is {scheme or '(none)'!r}: only http:// and https:// proxies are "
            "supported. The upstream will fail with 502. Continuing anyway."
        )
    if not parts.hostname:
        out.append("FELIX_PROXY has no host name. The upstream will fail with 502. Continuing anyway.")

    port: int | None = None
    try:
        port = parts.port
    except ValueError:
        out.append(
            "FELIX_PROXY port is not a valid TCP port (1-65535). "
            "The upstream will fail with 502. Continuing anyway."
        )
    else:
        if port is None:
            out.append(
                "FELIX_PROXY has no port (expected host:port). The upstream will fail with 502. "
                "Continuing anyway."
            )
        elif not 1 <= port <= 65535:
            out.append(f"FELIX_PROXY port {port} is outside 1-65535. The upstream will fail with 502. Continuing anyway.")

    user = parts.username or ""
    if "-session-" not in user.lower():
        hint = " looks like a rotating proxy" if "rotate" in user.lower() else " has no sticky session marker"
        out.append(
            f"FELIX_PROXY username{hint}. The ok.ru links are locked to the IP that resolved them "
            "(srcIp=), so they will fail once the exit IP changes. Use a sticky session "
            "(a username that contains '-session-'). Continuing anyway."
        )
    return out


async def proxy_reachable(raw: str | None = None, timeout: float = PROXY_TIMEOUT) -> str | None:
    """Open a TCP connection to the proxy. Returns a warning, never raises."""
    raw = settings.outbound_proxy if raw is None else raw
    if not raw:
        return None
    try:
        parts = urllib.parse.urlsplit(raw)
        host, port = parts.hostname, parts.port
    except ValueError:
        return None  # shape problems are already reported by proxy_warnings()
    if not host or port is None or (parts.scheme or "").lower() not in ("http", "https"):
        return None
    try:
        _, writer = await asyncio.wait_for(asyncio.open_connection(host, port), timeout=timeout)
    except (OSError, asyncio.TimeoutError) as exc:
        return (
            f"FELIX_PROXY {host}:{port} is not reachable as an HTTP proxy "
            f"({type(exc).__name__}: {exc}). Resolution and streaming will fail with 502. Continuing anyway."
        )
    writer.close()
    try:
        await writer.wait_closed()
    except Exception:  # noqa: BLE001 - closing is best effort
        pass
    return None
