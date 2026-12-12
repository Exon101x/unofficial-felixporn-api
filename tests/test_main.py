from __future__ import annotations

import asyncio
import time
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from app import main
from app.resolver import Quality, VideoInfo


class CacheExpiryTests(unittest.IsolatedAsyncioTestCase):
    def test_expired_zero_timestamp_is_not_treated_as_missing(self) -> None:
        info = VideoInfo(
            id="1",
            slug=None,
            title="test",
            page_url="https://example.test/video/1/",
            qualities=[
                Quality(
                    label="720",
                    height=720,
                    signed_url="https://cdn.example.test/video",
                    expires_at=0,
                )
            ],
        )
        self.assertIsNone(main._cache_ttl(info))

    async def test_links_near_expiry_are_not_cached(self) -> None:
        now = time.time()
        info = VideoInfo(
            id="987654321",
            slug="cache-expiry-regression",
            title="test",
            page_url="https://example.test/video/cache-expiry-regression/",
            qualities=[
                Quality(
                    label="720",
                    height=720,
                    signed_url="https://cdn.example.test/video",
                    cdn_url="https://cdn.example.test/video",
                    expires_at=now + 300,
                )
            ],
        )
        cache_keys = (
            "v:/video/987654321/",
            "id:987654321",
            "v:/video/cache-expiry-regression/",
        )
        for key in cache_keys:
            await main.cache.set(key, info, 3600)

        with patch.object(main.resolver, "resolve", new=AsyncMock(return_value=info)):
            resolved = await main.get_info("987654321", force=True)

        self.assertIs(resolved, info)
        for key in cache_keys:
            self.assertIsNone(await main.cache.get(key), key)


class StreamCancellationTests(unittest.IsolatedAsyncioTestCase):
    async def test_cancellation_during_open_releases_stream_slot(self) -> None:
        semaphore = asyncio.Semaphore(1)
        entered_open = asyncio.Event()

        async def blocked_open(*args, **kwargs):
            entered_open.set()
            await asyncio.Event().wait()

        request = SimpleNamespace(method="GET", headers={})
        with (
            patch.object(main, "_stream_sem", semaphore),
            patch.object(main, "_open_upstream", side_effect=blocked_open),
        ):
            task = asyncio.create_task(main._pipe("123", request, None, False))
            await asyncio.wait_for(entered_open.wait(), timeout=1)
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task

            await asyncio.wait_for(semaphore.acquire(), timeout=1)
            semaphore.release()


if __name__ == "__main__":
    unittest.main()
