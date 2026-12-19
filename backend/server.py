"""One shared SUMO run per presentation. No remote shell, file or control API."""
import argparse
import asyncio
from concurrent.futures import ThreadPoolExecutor
import contextlib
import hmac
from http import HTTPStatus
import json
from pathlib import Path
import re
import secrets
import signal
import sys
import time
import traceback

import availability
from websockets.asyncio.client import connect
from websockets.asyncio.server import serve
from websockets.exceptions import ConnectionClosed, WebSocketException

PUBLIC = "https://abhimanyusk13.github.io"
LOCAL = "http://127.0.0.1:8080"


def restrict(ws, request):
    if request.path != "/live":
        return ws.respond(HTTPStatus.NOT_FOUND, "No resource here.\n")


class Show:
    def __init__(self, source, token, rate=1):
        self.source, self.token, self.rate = source, token.encode("ascii"), rate
        self.viewers = set()
        self.task = None
        self.connecting = 0
        self.latest = None
        self.last_viewer = 0
        self.retired = asyncio.Event()

    async def client(self, ws):
        if self.connecting >= 12 or len(self.viewers) >= 12:
            return await ws.close(1013, "Busy")
        self.connecting += 1
        try:
            auth = await asyncio.wait_for(ws.recv(), 6)
            if self.retired.is_set():
                return await ws.close(1001, "Offline")
            if auth == "status":
                await ws.send("ready")
                return
            if not isinstance(auth, str) or not hmac.compare_digest(self.token, auth.encode()):
                return await ws.close(4401, "Invalid code")
        except (TimeoutError, ConnectionClosed):
            return
        finally:
            self.connecting -= 1
        if len(self.viewers) >= 12:
            return await ws.close(1013, "Busy")
        if self.task is None:
            self.latest = None
            self.task = asyncio.create_task(self.run())
        self.last_viewer = time.monotonic()
        q = asyncio.Queue(maxsize=1)
        self.viewers.add(q)
        if self.latest:
            q.put_nowait(self.latest)
        # A second incoming message is never a control command.
        incoming = asyncio.create_task(ws.recv())
        get = None
        try:
            while True:
                get = asyncio.create_task(q.get())
                await asyncio.wait({incoming, get}, return_when=asyncio.FIRST_COMPLETED)
                if incoming.done():
                    return await ws.close(1008, "Read only")
                record, done = get.result()
                if record is None:
                    return await ws.close(1011, "Engine error")
                await asyncio.wait_for(ws.send(record), 8)
                if done:
                    return await ws.close(1000, "Complete")
        except (TimeoutError, ConnectionClosed):
            pass
        finally:
            self.viewers.discard(q)
            self.last_viewer = time.monotonic()
            tasks = [t for t in (incoming,get) if t]
            for t in tasks:
                t.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)

    def publish(self, message, done):
        self.latest = message, done
        for q in self.viewers:
            if q.full():
                q.get_nowait()
            q.put_nowait(self.latest)

    async def run(self):
        # A slow viewer can skip a snapshot. Each one carries all completed contacts.
        history = []
        run_id = secrets.token_hex(6)
        start = None
        try:
            loop = asyncio.get_running_loop()
            with ThreadPoolExecutor(1) as pool:
                stream = self.source()
                try:
                    while True:
                        if not self.viewers and time.monotonic()-self.last_viewer>5:
                            return
                        frame = await loop.run_in_executor(pool, next, stream, None)
                        if frame is None:
                            raise RuntimeError("Unexpected end of stream")
                        ms, cars, contacts, done = frame
                        history.extend([[ms, *contact] for contact in contacts])
                        if start is None:
                            start = loop.time()
                        target = start + ms / (1000*self.rate)
                        await asyncio.sleep(max(0, target-loop.time()))
                        msg = dict(v=1, run=run_id, t=ms, cars=cars, events=history, done=done,
                                   lag_ms=round((loop.time()-target)*1000,1))
                        self.publish(json.dumps(msg, separators=(",",":"), allow_nan=False), done)
                        if done:
                            print(f"Finished {run_id}, {len(history)} contacts.", flush=True)
                            return
                finally:
                    await loop.run_in_executor(pool, stream.close)
        except Exception:
            traceback.print_exc()
            self.publish(None, True)
        finally:
            self.retired.set()


async def tunnel_url(proc):
    while line := await proc.stderr.readline():
        match = re.search(rb'https://([a-z0-9-]+\.trycloudflare\.com)\b',line)
        if match:
            return match.group(1).decode()
    raise RuntimeError("No Quick Tunnel address. Check cloudflared and its local configuration.")


async def probe(host, attempts=6, delay=1):
    """Wait for DNS, TLS and the public WebSocket upgrade. Never send a code."""
    for attempt in range(attempts):
        try:
            async with asyncio.timeout(5):
                async with connect(f"wss://{host}/live", origin=PUBLIC,
                                   open_timeout=3, close_timeout=1, max_size=128) as ws:
                    await ws.send("status")
                    if await ws.recv() == "ready":
                        return True
        except (OSError, WebSocketException):
            pass  # Quick Tunnel routes can take several seconds to become available.
        if attempt + 1 < attempts:
            await asyncio.sleep(delay)
    raise RuntimeError("Public WebSocket unavailable. No session was announced.")


async def startup(operation, stop, timeout):
    """Allow a signal or tunnel exit to interrupt a read-only startup check."""
    check = asyncio.create_task(operation)
    stopped = asyncio.create_task(stop.wait())
    try:
        await asyncio.wait((check, stopped), timeout=timeout, return_when=asyncio.FIRST_COMPLETED)
        if stop.is_set():
            return None
        if not check.done():
            raise RuntimeError("Quick Tunnel startup timed out. No session was announced.")
        return check.result()
    finally:
        check.cancel()
        stopped.cancel()
        await asyncio.gather(check, stopped, return_exceptions=True)


async def main(args):
    from engine import frames
    lab = args.lab.resolve()
    worker = args.worker.resolve() if args.worker else lab/'bin/live-worker'
    for path in (lab/'tools/mobility.py',lab/'bin/ns3-replay',worker):
        if not path.is_file():
            sys.exit(f"Missing {path}")
    stop = asyncio.Event()
    for sig in (signal.SIGINT,signal.SIGTERM,signal.SIGHUP):
        asyncio.get_running_loop().add_signal_handler(sig,stop.set)
    token = secrets.token_urlsafe(24)
    show = Show(lambda: frames(lab,worker), token)
    proc = drain = advertised = None
    async with serve(show.client,"127.0.0.1",8765,origins=[PUBLIC] if args.tunnel else [LOCAL],
                     process_request=restrict,max_size=128,max_queue=2,compression=None,
                     ping_interval=15,ping_timeout=15,open_timeout=6,close_timeout=2,server_header=None):
        try:
            if stop.is_set():
                return
            if args.tunnel:
                proc = await asyncio.create_subprocess_exec(
                    "cloudflared","tunnel","--url","http://127.0.0.1:8765",
                    stdout=asyncio.subprocess.DEVNULL,stderr=asyncio.subprocess.PIPE)
                host = await startup(tunnel_url(proc), stop, 45)
                if not host or stop.is_set():
                    return
                async def monitor():
                    try:
                        while await proc.stderr.readline():
                            pass
                    finally:
                        stop.set()
                drain = asyncio.create_task(monitor())
                if not await startup(probe(host), stop, 36) or stop.is_set():
                    return
                # Allow an in-flight write to finish so cleanup knows which SHA to retire.
                advertised = await asyncio.to_thread(availability.announce, host, 1800)
                if stop.is_set():
                    return
            print("Refresh the page, choose Live and paste this private viewer code.")
            print(token,flush=True)
            print("Press Ctrl+C to stop. The first viewer starts a fresh 200-car run.",flush=True)
            waits = [asyncio.create_task(e.wait()) for e in (stop,show.retired)]
            await asyncio.wait(waits, timeout=1800, return_when=asyncio.FIRST_COMPLETED)
            for task in waits:
                task.cancel()
            # Give the final snapshot a chance to reach connected viewers.
            if show.retired.is_set():
                await asyncio.sleep(1)
        finally:
            show.retired.set()
            if proc and proc.returncode is None:
                with contextlib.suppress(ProcessLookupError):
                    proc.terminate()
                try:
                    await asyncio.wait_for(proc.wait(),5)
                except TimeoutError:
                    with contextlib.suppress(ProcessLookupError):
                        proc.kill()
                    await proc.wait()
            if drain:
                drain.cancel()
                await asyncio.gather(drain, return_exceptions=True)
            if show.task:
                show.task.cancel()
                await asyncio.gather(show.task,return_exceptions=True)
            if advertised:
                try:
                    await asyncio.to_thread(availability.retire,advertised)
                except Exception:
                    print("Status cleanup failed. Tunnel closed. The announcement expires automatically.",file=sys.stderr)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("lab",type=Path)
    p.add_argument("--worker",type=Path)
    p.add_argument("--tunnel",action="store_true",help="Start a temporary Cloudflare Quick Tunnel")
    asyncio.run(main(p.parse_args()))
