from __future__ import annotations

import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from felixdl import Api, DownloadResult
from felixdl.api import _run
from felixdl.resolver import Quality, UpstreamError, VideoInfo

ROOT = Path(__file__).resolve().parents[1]


def make_info(label: str = "720", height: int = 720, expires_in: float | None = 3600) -> VideoInfo:
    return VideoInfo(
        id="123",
        slug="example",
        title="Example clip",
        page_url="https://example.test/video/example/",
        qualities=[
            Quality(
                label=label,
                height=height,
                signed_url="https://cdn.test/v",
                cdn_url="https://cdn.test/v",
                expires_at=None if expires_in is None else time.time() + expires_in,
            )
        ],
    )


class FakeResolver:
    """Stands in for the network resolver. No socket is opened."""

    def __init__(self, *infos: VideoInfo) -> None:
        self.infos = list(infos) or [make_info()]
        self.targets: list[str] = []
        self.closed = False

    async def resolve(self, target: str) -> VideoInfo:
        self.targets.append(target)
        return self.infos[min(len(self.targets) - 1, len(self.infos) - 1)]

    async def browse(self, page: int = 1, query: str | None = None) -> dict:
        return {"page": page, "query": query, "count": 0, "items": []}

    async def client(self):
        raise AssertionError("the test must patch Api._open")

    async def aclose(self) -> None:
        self.closed = True


class FakeResponse:
    def __init__(self, body: bytes = b"", status: int = 200, total: int | None = None) -> None:
        self.body = body
        self.status_code = status
        size = len(body) if total is None else total
        self.headers = {"content-length": str(size)} if size else {}
        self.closed = False

    async def aiter_bytes(self, size: int):
        for start in range(0, len(self.body), size):
            yield self.body[start:start + size]

    async def aclose(self) -> None:
        self.closed = True


class ResolveTests(unittest.IsolatedAsyncioTestCase):
    async def test_embedded_api_resolves_without_server_api_keys(self) -> None:
        fake = FakeResolver()
        with patch("felixdl.api.settings.api_keys", []):
            async with Api(resolver=fake) as api:
                info = await api.resolve("example")
        self.assertEqual(info.title, "Example clip")
        self.assertEqual(fake.targets, ["example"])

    async def test_second_resolve_uses_the_cache(self) -> None:
        fake = FakeResolver()
        async with Api(resolver=fake) as api:
            first = await api.resolve("example")
            second = await api.resolve("example")
        self.assertIs(first, second)
        self.assertEqual(fake.targets, ["example"])
        self.assertTrue(fake.closed)

    async def test_numeric_id_finds_the_slug_result(self) -> None:
        fake = FakeResolver()
        async with Api(resolver=fake) as api:
            await api.resolve("example")
            await api.resolve("123")
        self.assertEqual(fake.targets, ["example"])

    async def test_force_skips_the_cache(self) -> None:
        fake = FakeResolver()
        async with Api(resolver=fake) as api:
            await api.resolve("example")
            await api.resolve("example", force=True)
        self.assertEqual(len(fake.targets), 2)

    async def test_a_video_info_is_passed_through(self) -> None:
        info = make_info()
        fake = FakeResolver()
        async with Api(resolver=fake) as api:
            self.assertIs(await api.resolve(info), info)
        self.assertEqual(fake.targets, [])

    async def test_cache_seconds_zero_stores_nothing(self) -> None:
        fake = FakeResolver()
        async with Api(resolver=fake, cache_seconds=0) as api:
            await api.resolve("example")
            await api.resolve("example")
        self.assertEqual(len(fake.targets), 2)

    async def test_max_cache_zero_disables_cache(self) -> None:
        fake = FakeResolver()
        async with Api(resolver=fake, max_cache=0) as api:
            await api.resolve("example")
            await api.resolve("example")
        self.assertEqual(len(fake.targets), 2)

    def test_negative_max_cache_is_rejected(self) -> None:
        with self.assertRaisesRegex(ValueError, "max_cache must be zero"):
            Api(max_cache=-1)

    def test_sync_clone_preserves_cache_configuration(self) -> None:
        api = Api(max_cache=0)
        clone = api._clone()
        self.assertEqual(clone.max_cache, 0)

    async def test_browse_reaches_the_resolver(self) -> None:
        fake = FakeResolver()
        async with Api(resolver=fake) as api:
            page = await api.browse(2, "desk")
        self.assertEqual(page["page"], 2)
        self.assertEqual(page["query"], "desk")

    def test_browse_sync_uses_blocking_resolver(self) -> None:
        fake = FakeResolver()
        api = Api(resolver=fake)
        page = api.browse_sync(2, "desk")
        self.assertEqual(page["page"], 2)
        self.assertEqual(page["query"], "desk")
        self.assertTrue(fake.closed)


class DownloadTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = str(Path(self.temp.name) / "clip.mp4")

    async def test_download_writes_every_byte(self) -> None:
        body = b"x" * 5000
        seen: list[tuple[int, int | None]] = []
        api = Api(resolver=FakeResolver(), chunk_size=1024)
        with patch.object(Api, "_open", new=AsyncMock(return_value=FakeResponse(body))):
            result = await api.download(
                "example", self.path, progress=lambda got, total: seen.append((got, total))
            )
        self.assertEqual(Path(self.path).read_bytes(), body)
        self.assertEqual(result.bytes, 5000)
        self.assertEqual(result.quality, "720")
        self.assertTrue(result.complete)
        self.assertFalse(result.resumed)
        self.assertEqual(seen[-1], (5000, 5000))
        self.assertIsInstance(result, DownloadResult)

    async def test_limit_stops_a_partial_file(self) -> None:
        body = b"y" * 4000
        api = Api(resolver=FakeResolver())
        with patch.object(Api, "_open", new=AsyncMock(return_value=FakeResponse(body))):
            result = await api.download("example", self.path, limit=1000)
        self.assertEqual(Path(self.path).stat().st_size, 1000)
        self.assertFalse(result.complete)
        self.assertEqual(result.bytes, 1000)

    async def test_negative_limit_is_refused(self) -> None:
        api = Api(resolver=FakeResolver())
        with self.assertRaises(ValueError):
            await api.download("example", self.path, limit=-1)

    async def test_resume_appends_when_the_range_is_honoured(self) -> None:
        Path(self.path).write_bytes(b"a" * 100)
        api = Api(resolver=FakeResolver())
        response = FakeResponse(b"b" * 50, status=206, total=50)
        response.headers["content-range"] = "bytes 100-149/150"
        with patch.object(Api, "_open", new=AsyncMock(return_value=response)):
            result = await api.download("example", self.path, resume=True)
        self.assertEqual(Path(self.path).read_bytes(), b"a" * 100 + b"b" * 50)
        self.assertTrue(result.resumed)
        self.assertTrue(result.complete)

    async def test_resume_rejects_mismatched_content_range_without_appending(self) -> None:
        Path(self.path).write_bytes(b"a" * 100)
        api = Api(resolver=FakeResolver())
        response = FakeResponse(b"b" * 50, status=206, total=50)
        response.headers["content-range"] = "bytes 0-49/150"
        with (
            patch.object(Api, "_open", new=AsyncMock(return_value=response)),
            self.assertRaisesRegex(UpstreamError, "invalid Content-Range"),
        ):
            await api.download("example", self.path, resume=True)
        self.assertEqual(Path(self.path).read_bytes(), b"a" * 100)
        self.assertTrue(response.closed)

    async def test_limited_download_without_length_is_reported_incomplete(self) -> None:
        api = Api(resolver=FakeResolver())
        with patch.object(Api, "_open", new=AsyncMock(return_value=FakeResponse(b"x" * 2000, total=0))):
            result = await api.download("example", self.path, limit=1000)
        self.assertEqual(Path(self.path).stat().st_size, 1000)
        self.assertFalse(result.complete)

    async def test_unknown_quality_is_reported(self) -> None:
        api = Api(resolver=FakeResolver())
        with self.assertRaises(Exception) as caught:
            await api.download("example", self.path, quality="4096")
        self.assertIn("not offered", str(caught.exception))

    async def test_result_to_dict(self) -> None:
        result = DownloadResult("a.mp4", 10, 1.23456, "720", True, False)
        self.assertEqual(result.to_dict()["seconds"], 1.235)
        self.assertTrue(result.to_dict()["complete"])


class StreamTests(unittest.IsolatedAsyncioTestCase):
    async def test_stream_retries_once_on_a_dead_link(self) -> None:
        calls: list[int] = []

        async def open_link(_quality, offset: int):
            calls.append(offset)
            if len(calls) == 1:
                raise UpstreamError("CDN rejected link (HTTP 410)")
            return FakeResponse(b"hello")

        fake = FakeResolver(make_info(), make_info())
        with patch.object(Api, "_open", new=AsyncMock(side_effect=open_link)):
            async with Api(resolver=fake) as api:
                chunks = [chunk async for chunk in api.stream("example")]
        self.assertEqual(b"".join(chunks), b"hello")
        self.assertEqual(len(calls), 2)
        self.assertEqual(len(fake.targets), 2)  # one fresh resolve

    async def test_stream_raises_when_the_retry_fails_too(self) -> None:
        fake = FakeResolver(make_info(), make_info())
        with patch.object(Api, "_open", new=AsyncMock(side_effect=UpstreamError("gone"))):
            async with Api(resolver=fake) as api:
                with self.assertRaises(UpstreamError):
                    [chunk async for chunk in api.stream("example")]

    async def test_stream_keeps_the_offset(self) -> None:
        offsets: list[int] = []

        async def open_link(_quality, offset: int):
            offsets.append(offset)
            response = FakeResponse(b"tail", status=206, total=2052)
            response.headers["content-range"] = f"bytes {offset}-{offset + 3}/2052"
            return response

        fake = FakeResolver()
        with patch.object(Api, "_open", new=AsyncMock(side_effect=open_link)):
            async with Api(resolver=fake) as api:
                chunks = [chunk async for chunk in api.stream("example", offset=2048)]
        self.assertEqual(offsets, [2048])
        self.assertEqual(b"".join(chunks), b"tail")

    async def test_stream_rejects_upstream_that_ignores_range(self) -> None:
        response = FakeResponse(b"whole file")
        fake = FakeResolver()
        with (
            patch.object(Api, "_open", new=AsyncMock(return_value=response)),
            self.assertRaisesRegex(UpstreamError, "did not honor"),
        ):
            async with Api(resolver=fake) as api:
                [chunk async for chunk in api.stream("example", offset=2048)]
        self.assertTrue(response.closed)

    async def test_negative_offset_is_refused(self) -> None:
        fake = FakeResolver()
        async with Api(resolver=fake) as api:
            with self.assertRaises(ValueError):
                [chunk async for chunk in api.stream("example", offset=-5)]


class LifetimeTests(unittest.TestCase):
    def test_with_closes_the_client(self) -> None:
        fake = FakeResolver()
        with Api(resolver=fake) as api:
            self.assertIs(api.resolver, fake)
        self.assertTrue(fake.closed)

    def test_sync_resolve_uses_a_short_lived_client(self) -> None:
        fake = FakeResolver()
        api = Api(resolver=fake)
        info = api.resolve_sync("example")
        self.assertEqual(info.title, "Example clip")
        self.assertTrue(fake.closed)

    def test_blocking_call_inside_a_loop_is_refused(self) -> None:
        import asyncio

        async def call():
            return await Api().resolve("example")

        async def main():
            with self.assertRaises(RuntimeError):
                _run(call)

        asyncio.run(main())


class ImportTests(unittest.TestCase):
    def test_import_felixdl_does_not_load_fastapi(self) -> None:
        code = "import sys, felixdl; raise SystemExit(1 if 'fastapi' in sys.modules else 0)"
        result = subprocess.run(
            [sys.executable, "-c", code], cwd=str(ROOT), capture_output=True, text=True
        )
        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
