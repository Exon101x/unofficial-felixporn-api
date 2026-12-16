from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx

from felixdl import Api
from felixdl.resolver import Quality, VideoInfo


def _info() -> VideoInfo:
    return VideoInfo(
        id="123",
        slug="example",
        title="Example",
        page_url="https://www.felixporn.com/video/example/",
        qualities=[
            Quality(
                label="720",
                height=720,
                signed_url="https://cdn.example/video",
                cdn_url="https://cdn.example/video",
            )
        ],
    )


class InProcessApiTests(unittest.IsolatedAsyncioTestCase):
    async def test_resolve_and_browse_do_not_require_server_credentials(self) -> None:
        info = _info()
        resolver = SimpleNamespace(
            resolve=AsyncMock(return_value=info),
            browse=AsyncMock(return_value={"page": 1, "count": 0, "items": []}),
            aclose=AsyncMock(),
        )

        async with Api(resolver=resolver) as api:
            resolved = await api.resolve("example")
            listing = await api.browse(query="example")

        self.assertIs(resolved, info)
        self.assertEqual(listing["items"], [])
        resolver.resolve.assert_awaited_once_with("example")
        resolver.browse.assert_awaited_once_with(1, "example")

    async def test_download_writes_bytes_directly_from_the_cdn(self) -> None:
        info = _info()
        client = httpx.AsyncClient(
            transport=httpx.MockTransport(
                lambda request: httpx.Response(
                    200,
                    headers={"content-length": "5"},
                    content=b"video",
                    request=request,
                )
            )
        )
        resolver = SimpleNamespace(
            client=AsyncMock(return_value=client),
            aclose=client.aclose,
        )

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "video.mp4"
            async with Api(resolver=resolver) as api:
                result = await api.download(info, path, quality="720")

            self.assertEqual(path.read_bytes(), b"video")
            self.assertEqual(result.bytes, 5)
            self.assertTrue(result.complete)


class InProcessSyncApiTests(unittest.TestCase):
    def test_resolve_sync_uses_injected_resolver_without_server_credentials(self) -> None:
        info = _info()
        resolver = SimpleNamespace(
            resolve=AsyncMock(return_value=info),
            aclose=AsyncMock(),
        )

        resolved = Api(resolver=resolver).resolve_sync("example")

        self.assertIs(resolved, info)
        resolver.resolve.assert_awaited_once_with("example")
        resolver.aclose.assert_awaited_once()
