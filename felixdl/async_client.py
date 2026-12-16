"""Async helper for resolving and downloading several videos from Felixdl."""
from __future__ import annotations

import asyncio
import os
import re
import time
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx


ProgressCallback = Callable[[str, int, int | None], None]


async def async_batch_download(
    targets: Sequence[str],
    *,
    api_url: str = "http://127.0.0.1:8000",
    api_key: str,
    output_dir: str | os.PathLike[str] = ".",
    quality: str | None = None,
    concurrency: int = 2,
    retries: int = 2,
    progress: ProgressCallback | None = None,
) -> list[dict[str, Any]]:
    """Resolve and download each target; individual failures do not stop the queue.

    The result list preserves input order. Each entry contains ``ok`` and either
    a local ``path``/``bytes`` pair or an ``error`` string.
    """
    if concurrency < 1:
        raise ValueError("concurrency must be at least 1")
    if retries < 0:
        raise ValueError("retries must not be negative")
    output = Path(output_dir)
    output.mkdir(parents=True, exist_ok=True)
    base = api_url.rstrip("/")
    headers = {"X-API-Key": api_key} if api_key else {}
    timeout = httpx.Timeout(60, read=300)
    semaphore = asyncio.Semaphore(concurrency)
    results: list[dict[str, Any] | None] = [None] * len(targets)

    async with httpx.AsyncClient(base_url=base, headers=headers, timeout=timeout) as client:
        async def one(index: int, target: str) -> None:
            async with semaphore:
                for attempt in range(retries + 1):
                    partial: Path | None = None
                    try:
                        resolved = await client.get("/api/resolve", params={"url": target})
                        resolved.raise_for_status()
                        info = resolved.json()
                        qualities = info.get("qualities") or []
                        if not qualities:
                            raise ValueError("video has no available qualities")
                        selected = next(
                            (item for item in qualities if str(item["label"]) == str(quality)),
                            None,
                        ) if quality else None
                        if quality and selected is None:
                            offered = ", ".join(str(item["label"]) for item in qualities)
                            raise ValueError(f"quality {quality} is not offered; available: {offered}")
                        selected = selected or qualities[-1]
                        label = str(selected["label"])
                        identifier = str(info["id"])
                        download_path = urlparse(selected["download_url"]).path
                        started = time.monotonic()
                        total = 0
                        filename = re.sub(
                            r"[^\w.-]+",
                            "_",
                            f"{index + 1:03d}-{info.get('slug') or identifier}-{identifier}-{label}.mp4",
                        )[:180]
                        destination = output / filename
                        partial = destination.with_name(destination.name + ".part")
                        received = 0
                        with partial.open("wb") as stream:
                            async with client.stream("GET", download_path) as response:
                                response.raise_for_status()
                                raw_total = response.headers.get("content-length")
                                total = int(raw_total) if raw_total and raw_total.isdigit() else 0
                                async for chunk in response.aiter_bytes(256 * 1024):
                                    stream.write(chunk)
                                    received += len(chunk)
                                    if progress:
                                        progress(target, received, total or None)
                        os.replace(partial, destination)
                        results[index] = {
                            "target": target,
                            "ok": True,
                            "path": str(destination),
                            "bytes": received,
                            "attempts": attempt + 1,
                            "seconds": max(time.monotonic() - started, 0.001),
                        }
                        return
                    except (httpx.TransportError, httpx.HTTPStatusError) as exc:
                        if partial:
                            partial.unlink(missing_ok=True)
                        transient = (
                            not isinstance(exc, httpx.HTTPStatusError)
                            or exc.response.status_code == 429
                            or exc.response.status_code >= 500
                        )
                        if not transient or attempt >= retries:
                            results[index] = {
                                "target": target,
                                "ok": False,
                                "error": str(exc),
                                "attempts": attempt + 1,
                            }
                            return
                        await asyncio.sleep(min(0.5 * (2**attempt), 4))
                    except asyncio.CancelledError:
                        if partial:
                            partial.unlink(missing_ok=True)
                        raise
                    except (ValueError, KeyError, OSError) as exc:
                        if partial:
                            partial.unlink(missing_ok=True)
                        results[index] = {
                            "target": target,
                            "ok": False,
                            "error": str(exc),
                            "attempts": attempt + 1,
                        }
                        return
                    except Exception as exc:
                        if partial:
                            partial.unlink(missing_ok=True)
                        results[index] = {
                            "target": target,
                            "ok": False,
                            "error": f"{type(exc).__name__}: {exc}",
                            "attempts": attempt + 1,
                        }
                        return

        await asyncio.gather(*(one(index, str(target)) for index, target in enumerate(targets)))
    return [result or {"target": str(targets[index]), "ok": False, "error": "download did not complete"} for index, result in enumerate(results)]
