"""felixdl - resolve felixporn video pages to direct CDN links.

One call:

    import asyncio
    from felixdl import resolve

    info = asyncio.run(resolve("some-slug"))
    print(info.title, info.available())

Many calls, or a saved file (no server needed):

    import asyncio
    from felixdl import Api

    async def main():
        async with Api() as api:
            info = await api.resolve("some-slug")
            await api.download(info, "clip.mp4", quality="1080")

    asyncio.run(main())

Server use (needs the `server` extra):

    uvicorn felixdl.main:app
"""
from __future__ import annotations

import asyncio

from .api import Api, DownloadResult
from .async_client import async_batch_download
from .resolver import NotFound, Quality, Resolver, UpstreamError, VideoInfo

__all__ = [
    "Api",
    "DownloadResult",
    "NotFound",
    "Quality",
    "Resolver",
    "UpstreamError",
    "VideoInfo",
    "async_batch_download",
    "resolve",
    "resolve_sync",
]


async def resolve(target: str) -> VideoInfo:
    """Resolve a page URL, a slug or a numeric id to a `VideoInfo`.

    Opens one HTTP client, resolves the video, then closes the client.
    Use `Api` or `Resolver` when you make many calls.
    """
    resolver = Resolver()
    try:
        return await resolver.resolve(target)
    finally:
        await resolver.aclose()


def resolve_sync(target: str) -> VideoInfo:
    """Blocking wrapper for `resolve`, for scripts that do not use async."""
    return asyncio.run(resolve(target))
