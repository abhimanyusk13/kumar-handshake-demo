"""Run python3 tests/live_backend.py with websockets 16. No external services."""
import asyncio
import base64
import json
import logging
from pathlib import Path
import signal
import sys
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from websockets.asyncio.client import connect
from websockets.asyncio.server import serve
from websockets.exceptions import InvalidStatus

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
import availability
import server


class Session(unittest.IsolatedAsyncioTestCase):
    def frames(self):
        self.starts += 1
        try:
            yield 0, [[0, 10, 0]], [[0, 0, 1, 2, 4, 5, 2]], False
            if not self.release.wait(8):
                raise RuntimeError("test timed out")
            yield 500, [], [[0, 1, 1, 2, 4, 5, 4]], True
        finally:
            self.stopped.set()

    async def asyncSetUp(self):
        self.starts = 0
        self.release = threading.Event()
        self.stopped = threading.Event()
        self.show = server.Show(self.frames, "test-code", rate=100)
        self.listener = await serve(self.show.client, "127.0.0.1", 0,
            origins=[server.PUBLIC], process_request=server.restrict, max_size=128,
            logger=logging.Logger("local-test", logging.CRITICAL))
        self.url = f"ws://127.0.0.1:{self.listener.sockets[0].getsockname()[1]}/live"

    async def asyncTearDown(self):
        self.release.set()
        self.listener.close()
        await self.listener.wait_closed()
        if self.show.task:
            await asyncio.wait_for(self.show.task, 3)

    def client(self, origin=server.PUBLIC):
        return connect(self.url, origin=origin, proxy=None, open_timeout=2, close_timeout=2)

    async def test_probe(self):
        with patch.object(server, "connect", side_effect=[OSError(), self.client()]) as call:
            self.assertTrue(await server.probe("test.trycloudflare.com", attempts=2, delay=0))
            self.assertEqual(call.call_count, 2)
            self.assertEqual(call.call_args.args, ("wss://test.trycloudflare.com/live",))
            self.assertEqual(call.call_args.kwargs["origin"], server.PUBLIC)
            self.assertIsNone(self.show.task)
        with patch.object(server, "connect", side_effect=OSError()) as call:
            with self.assertRaisesRegex(RuntimeError, "unavailable"):
                await server.probe("test.trycloudflare.com", attempts=2, delay=0)
            self.assertEqual(call.call_count, 2)

    async def test_gate(self):
        with self.assertRaises(InvalidStatus) as rejection:
            async with self.client("https://example.invalid"):
                self.fail("bad origin accepted")
        self.assertEqual(rejection.exception.response.status_code, 403)
        async with self.client() as ws:
            await ws.send("status")
            self.assertEqual(await asyncio.wait_for(ws.recv(), 2), "ready")
        async with self.client() as ws:
            await ws.send("incorrect")
            await asyncio.wait_for(ws.wait_closed(), 2)
            self.assertEqual(ws.close_code, 4401)
        self.assertEqual(self.starts, 0)
        self.assertIsNone(self.show.task)

    async def test_shared_run(self):
        async with self.client() as a, self.client() as b:
            await a.send("test-code")
            first = json.loads(await asyncio.wait_for(a.recv(), 2))
            await b.send("test-code")
            self.assertEqual(json.loads(await asyncio.wait_for(b.recv(), 2)), first)
            self.assertFalse(first["done"])
            self.release.set()
            final = json.loads(await asyncio.wait_for(a.recv(), 2))
            self.assertEqual(json.loads(await asyncio.wait_for(b.recv(), 2)), final)
            self.assertEqual(first["run"], final["run"])
            self.assertTrue(final["done"])
            self.assertEqual(final["events"], first["events"] + [[500, 0, 1, 1, 2, 4, 5, 4]])
            await asyncio.wait_for(a.wait_closed(), 2)
            self.assertEqual(a.close_code, 1000)
        await asyncio.wait_for(self.show.retired.wait(), 2)
        self.assertTrue(self.stopped.is_set())
        async with self.client() as ws:
            await ws.send("test-code")
            await asyncio.wait_for(ws.wait_closed(), 2)
            self.assertEqual(ws.close_code, 1001)
        self.assertEqual(self.starts, 1)

    async def test_idle_retirement(self):
        def ongoing():
            try:
                for t in range(0, 20000, 500):
                    yield t, [], [], False
            finally:
                self.stopped.set()
        self.show.source = ongoing
        self.show.rate = 1
        async with self.client() as ws:
            await ws.send("test-code")
            await asyncio.wait_for(ws.recv(), 2)
        await asyncio.wait_for(self.show.retired.wait(), 8)
        self.assertTrue(self.stopped.is_set())
        self.assertFalse(self.show.latest[1])


class Startup(unittest.IsolatedAsyncioTestCase):
    async def test_cancel_pending_probe(self):
        stop = asyncio.Event()
        async def pending():
            stop.set()
            await asyncio.Event().wait()
        result = await asyncio.wait_for(server.startup(pending(), stop, 30), 1)
        self.assertIsNone(result)

    async def test_hangup_during_announcement(self):
        loop = asyncio.get_running_loop()
        handlers = {}
        proc = MagicMock(returncode=None, wait=AsyncMock(return_value=0))
        proc.stderr = asyncio.StreamReader()
        proc.stderr.feed_data(b"https://test.trycloudflare.com\n")
        def announce(host, duration):
            loop.call_soon_threadsafe(handlers[signal.SIGHUP])
            return "version"
        args = SimpleNamespace(lab=Path("."), worker=None, tunnel=True)
        with (patch.object(Path, "is_file", return_value=True),
              patch.object(loop, "add_signal_handler", side_effect=handlers.__setitem__),
              patch.object(server, "serve"),
              patch.object(asyncio, "create_subprocess_exec", return_value=proc),
              patch.object(server, "probe", return_value=True) as probe,
              patch.object(availability, "announce", side_effect=announce),
              patch.object(availability, "retire") as retire):
            await asyncio.wait_for(server.main(args), 2)
            probe.assert_awaited_once_with("test.trycloudflare.com")
            proc.terminate.assert_called_once()
            retire.assert_called_once_with("version")


class Announcement(unittest.TestCase):
    @patch.object(availability, "_gh")
    def test_public_record(self, gh):
        gh.side_effect = [{"sha":"initial"}, {"content":{"sha":"issued"}}, {}]
        host = "example.trycloudflare.com"
        with patch.object(availability.time, "time", return_value=1000):
            sha = availability.announce(host, 1800)
        self.assertEqual(sha, "issued")
        availability.retire(sha)
        for call, prev, domain, expiry in zip(gh.call_args_list[1:],
                ["initial", "issued"], [host, None], [2800, 0], strict=True):
            body = json.loads(call.kwargs["payload"])
            self.assertEqual(body["branch"], "live-status")
            self.assertEqual(body["sha"], prev)
            record = json.loads(base64.b64decode(body["content"]))
            self.assertEqual(record, {"v":1, "host":domain, "expires":expiry})


if __name__ == "__main__":
    unittest.main()
