"""Runs the real API and a real headless Chromium against the mock page. Instagram is never contacted."""
import asyncio
import socket
from dataclasses import replace
from contextlib import asynccontextmanager

import httpx
import pytest
import uvicorn

from app.config import Config, Timing
from app.main import create_app
from app.mock_instagram import MockState, conversation

FAST = Timing(poll=0.04, settle=0.1, scroll_wait=0.12, load_timeout=2.5, ui_timeout=1.5, verify_timeout=1.5,
              top_confirm_rounds=3, monitor=0.3)


class Harness:
    def __init__(self, http, mock, service):
        self.http, self.mock, self.service = http, mock, service

    async def ok(self, method, path, **json):
        r = await self.http.request(method, path, json=json or None)
        assert r.status_code == 200, r.text
        return r.json()

    async def state(self):
        return await self.ok("GET", "/api/state")

    async def until(self, *statuses, timeout=60):
        for _ in range(int(timeout / 0.05)):
            job = (await self.state())["job"]
            if job and job["status"] in statuses:
                return job
            await asyncio.sleep(0.05)
        raise AssertionError(f"job never reached {statuses}: {job}")

    async def done(self, method, path, **json):
        await self.ok(method, path, **json)
        return await self.until("finished", "failed", "stopped")

    async def open(self, name="Ada"):
        assert (await self.done("POST", "/api/browser/connect"))["status"] == "finished"
        assert (await self.done("POST", "/api/conversations/discover"))["status"] == "finished"
        conv = next(c for c in await self.ok("GET", "/api/conversations") if c["display_name"] == name)
        job = await self.done("POST", f"/api/conversations/{conv['id']}/select")
        assert job["status"] == "finished", job
        return conv

    async def analyse(self):
        job = await self.done("POST", "/api/analysis/start")
        return job, (await self.state())["analysis"]

    async def start_cleanup(self, dry_run=False, types=("text", "photo", "video", "post", "reel", "voice", "other")):
        t = await self.ok("POST", "/api/cleanup/prepare", types=list(types))
        await self.ok("POST", "/api/cleanup/start", token=t["token"], dry_run=dry_run,
                      confirm_count=None if dry_run else t["count"])
        return t

    async def codes(self):
        return [x["code"] for x in await self.ok("GET", "/api/logs?size=500")]


@pytest.fixture
def mock():
    return MockState(threads={
        "71": {"name": "Ada", "username": "ada.l", "messages": conversation(45, 100)},
        "72": {"name": "Çağrı Işık", "username": "cagri", "messages": conversation(6, 1000)},
        "73": {"name": "Deniz", "username": "deniz.a", "messages": conversation(4, 2000)},
        "74": {"name": "Deniz", "username": "deniz.b", "messages": conversation(4, 3000)},
        **{str(80 + i): {"name": f"Kişi {i}", "username": f"k{i}", "messages": conversation(3, 5000 + 10 * i)}
           for i in range(14)}})


@asynccontextmanager
async def serve(tmp_path, mock):
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    cfg = Config(data_dir=tmp_path, port=port, demo=True, base_url=f"http://127.0.0.1:{port}/mock", headless=True, timing=replace(FAST))
    app = create_app(cfg, mock)
    server = uvicorn.Server(uvicorn.Config(app, log_level="warning"))
    task = asyncio.create_task(server.serve(sockets=[sock]))
    while not server.started:
        await asyncio.sleep(0.02)
    app.state.service.db.set_settings({"action_delay": 0})
    async with httpx.AsyncClient(base_url=f"http://127.0.0.1:{port}", headers={"x-idc": "1"}, timeout=20) as http:
        try:
            yield Harness(http, mock, app.state.service)
        finally:
            server.should_exit = True
            await task


@pytest.fixture
async def h(tmp_path, mock):
    async with serve(tmp_path, mock) as harness:
        yield harness
