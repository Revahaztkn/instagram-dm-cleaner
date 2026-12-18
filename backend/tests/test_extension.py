"""The browser extension in a real Chromium. www.instagram.com is answered by the mock page; nothing leaves this computer."""
import asyncio
import json
import re
import shutil
import socket
from pathlib import Path

import httpx
import pytest
import uvicorn
from playwright.async_api import async_playwright, expect

from app.mock_instagram import MockState, conversation, create_mock

ROOT = Path(__file__).resolve().parents[2]
EXT = ROOT / "extension"
FAST = {"poll": 40, "settle": 100, "scroll": 120, "load": 2500, "ui": 1500, "verify": 1500, "top": 3}


def mine(mock, thread="71"):
    return [m["id"] for m in mock.messages(thread) if m["mine"]]


class Page:
    def __init__(self, page, mock, errors):
        self.page, self.mock, self.errors = page, mock, errors

    def button(self, name):
        return self.page.locator("#idc-panel").get_by_role("button", name=re.compile(name))

    async def open(self, thread="71"):
        await self.page.goto(f"https://www.instagram.com/direct/t/{thread}/")

    async def finished(self, words="tamamlandı", timeout=60_000):
        await expect(self.page.locator("#idc-panel").get_by_role("status")).to_contain_text(words, timeout=timeout)

    async def analyse(self):
        await self.button("analiz et").click()
        await self.finished()

    async def stats(self):
        return [int(x) for x in await self.page.locator("#idc-panel dd").all_inner_texts()]

    async def unsend(self, count=None):
        await self.page.get_by_role("radio").nth(1).check()
        await self.button(r"mesajı geri al$").click()
        count = count or len(mine(self.mock))
        box = self.page.locator("#idc-panel #count")
        await box.fill(str(count + 1))
        await expect(self.button("^Mesajları geri al$")).to_be_disabled()
        await box.fill(str(count))
        await self.button("^Mesajları geri al$").click()


@pytest.fixture
def mock():
    return MockState(threads={"71": {"name": "Ada", "username": "ada.l", "messages": conversation(45, 100)},
                              "72": {"name": "Çağrı Işık", "username": "cagri", "messages": conversation(6, 1000)}})


@pytest.fixture
async def x(tmp_path, mock, request):
    options = {"delay": 0, "limit": 0, "timing": FAST, **getattr(request, "param", {})}
    ext = tmp_path / "ext"
    shutil.copytree(EXT, ext)
    panel = (ext / "panel.js").read_text("utf-8").replace("delay: 4, limit: 3", f"delay: {options['delay']}, limit: {options['limit']}")
    (ext / "panel.js").write_text(f"window.__idcTiming = {json.dumps(options['timing'])};\n{panel}", "utf-8")
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    server = uvicorn.Server(uvicorn.Config(create_mock(mock), log_level="warning"))
    task = asyncio.create_task(server.serve(sockets=[sock]))
    while not server.started:
        await asyncio.sleep(0.02)
    async with httpx.AsyncClient(base_url=f"http://127.0.0.1:{sock.getsockname()[1]}", timeout=20) as http, async_playwright() as pw:
        ctx = await pw.chromium.launch_persistent_context(
            str(tmp_path / "profile"), channel="chromium", headless=True, viewport={"width": 1440, "height": 820},
            args=[f"--disable-extensions-except={ext}", f"--load-extension={ext}"])

        async def answer(route):
            url = route.request.url.split("instagram.com", 1)[1]
            r = await http.request(route.request.method, url)
            await route.fulfill(status=r.status_code, body=r.content, headers={
                "content-type": r.headers.get("content-type", "text/plain"), **({"location": r.headers["location"]} if "location" in r.headers else {})})

        await ctx.route("**/*", lambda route: answer(route) if "://www.instagram.com/" in route.request.url else route.abort())
        page = ctx.pages[0]
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        yield Page(page, mock, errors)
        await ctx.close()
    server.should_exit = True
    await task


async def test_analysis_and_dry_run_change_nothing(x, mock):
    await x.open()
    await x.analyse()
    n = len(mine(mock))
    assert await x.stats() == [45, n, n, 0]
    await x.button("mesajı dene").click()
    await x.finished(r"Deneme tamamlandı")
    assert mock.unsent == []
    await expect(x.page.locator("#idc-panel .job")).to_contain_text(f"{n} başarılı, 0 atlandı, 0 başarısız")
    assert x.errors == []


async def test_unsend_removes_exactly_own_messages(x, mock):
    ids, theirs = mine(mock), [m["id"] for m in mock.messages("71") if not m["mine"]]
    await x.open()
    await x.analyse()
    await x.unsend()
    await x.finished("Geri alma tamamlandı", 90_000)
    assert sorted(mock.unsent) == ids
    assert [m["id"] for m in mock.messages("71")] == theirs
    assert (await x.stats())[2:] == [0, len(ids)]


@pytest.mark.parametrize("x", [{"limit": 3}], indirect=True)
async def test_limit_takes_only_the_newest(x, mock):
    ids = mine(mock)
    await x.open()
    await x.analyse()
    await x.unsend(3)
    await x.finished("Geri alma tamamlandı")
    assert sorted(mock.unsent) == ids[-3:]
    await x.unsend(3)  # the same analysis can be continued
    await expect(x.page.locator("#idc-panel dd").nth(3)).to_have_text("6", timeout=20_000)
    assert sorted(mock.unsent) == ids[-6:]


@pytest.mark.parametrize("x", [{"timing": {**FAST, "scroll": 800}}], indirect=True)
async def test_jumping_list_is_counted_fully(x, mock):
    mock.threads["71"]["messages"] = conversation(64, 100)
    await x.open()
    await x.analyse()
    assert (await x.stats())[0] == 64


@pytest.mark.parametrize("x", [{"delay": 1}], indirect=True)
async def test_pause_stop_and_changing_chat(x, mock):
    await x.open()
    await x.analyse()
    await x.unsend()
    while len(mock.unsent) < 2:
        await asyncio.sleep(0.05)
    await x.button("Duraklat").click()
    await asyncio.sleep(1)
    held = len(mock.unsent)
    await asyncio.sleep(1.5)
    assert len(mock.unsent) == held
    await x.button("Sürdür").click()
    while len(mock.unsent) == held:
        await asyncio.sleep(0.05)
    await x.page.get_by_text("Çağrı Işık").first.click()
    await expect(x.page.locator("#idc-panel [role=alert]")).to_contain_text("Başka bir sohbete geçildi", timeout=10_000)
    assert len(mock.messages("72")) == 6
    count = len(mock.unsent)
    await x.analyse()
    await x.unsend(len(mine(mock, "72")))
    while len(mock.unsent) == count:
        await asyncio.sleep(0.05)
    await x.button("Durdur").click()
    await x.finished("durduruldu")
    count = len(mock.unsent)
    await asyncio.sleep(1.5)
    assert len(mock.unsent) == count


@pytest.mark.parametrize("change, text", [
    ({"refuse": "all"}, "3 mesaj geri alınamadı"), ({"rate_limit_after": 2}, "geçici olarak sınırladı"),
    ({"strange_dialog": True}, "Tanınmayan bir pencere")])
async def test_trouble_stops_the_run(x, mock, change, text):
    ids = mine(mock)
    for k, v in change.items():
        setattr(mock, k, set(ids) if v == "all" else v)
    await x.open()
    await x.analyse()
    await x.unsend()
    await expect(x.page.locator("#idc-panel [role=alert]")).to_contain_text(text, timeout=30_000)
    assert len(mock.unsent) == (mock.rate_limit_after or 0)


async def test_language_and_visibility(x, mock):
    mock.lang, mock.virtual = "en", True
    await x.open()
    await x.button("EN").click()
    await expect(x.button("Analyse this chat")).to_be_visible()
    text = await x.page.locator("#idc-panel .panel").inner_text()
    assert "Ayarlar" not in text and "Kayıtlar" not in text
    await x.page.reload()
    await x.button("Analyse this chat").click()  # remembered
    await x.finished("finished")
    assert (await x.stats())[0] == 45


def test_files_are_consistent():
    assert (EXT / "dom.js").read_text("utf-8") == (ROOT / "backend/app/dom.js").read_text("utf-8")
    text = json.loads((EXT / "text.js").read_text("utf-8").split("=", 1)[1].rstrip(";\n"))
    flat = lambda t: {f"{g}.{k}" for g, v in t.items() for k in v}
    assert flat(text["tr"]) == flat(text["en"])
    code = (EXT / "core.js").read_text("utf-8") + (EXT / "panel.js").read_text("utf-8") + (EXT / "dom.js").read_text("utf-8")
    used = set(re.findall(r't\("(\w+\.\w+)"', code))
    used |= {f"errors.{c}" for c in re.findall(r'Fault\("(\w+)"', code)} | {f"logs.{c}" for c in re.findall(r'onLog\("(\w+)"', code)}
    used |= {f"errors.{c}" for c in re.findall(r'"(\w+_required|rate_limited)"', code)}
    assert used <= flat(text["tr"]), used - flat(text["tr"])
    manifest = json.loads((EXT / "manifest.json").read_text("utf-8"))
    assert manifest["permissions"] == ["storage"]
    assert "fetch(" not in code and "cookie" not in code.replace("cookies", "")
