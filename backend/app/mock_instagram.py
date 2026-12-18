"""A stand-in for Instagram's message page, used by the tests and by demo mode.

It copies the structure the cleaner relies on (reversed scroller, lazy loading,
hover menu, confirmation dialog) and can misbehave on request. It never
contacts Instagram.
"""
from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, RedirectResponse

PAGE = Path(__file__).with_name("mock_instagram.html")


@dataclass
class MockState:
    threads: dict[str, dict] = field(default_factory=dict)
    lang: str = "tr"
    batch: int = 20
    logged_in: bool = True
    challenge: bool = False
    captcha: bool = False
    broken: bool = False  # message list container renamed
    header: bool = True  # profile card at the beginning of the chat
    links: bool = False  # chat rows are links instead of buttons
    virtual: bool = False  # far-away rows are unmounted
    no_unsend: set[int] = field(default_factory=set)
    refuse: set[int] = field(default_factory=set)  # server refuses, row comes back
    rate_limit_after: int | None = None
    strange_dialog: bool = False
    wrong_header: bool = False
    scroll_only: bool = False  # older messages load only after a scroll event
    stall: bool = False  # older messages never arrive
    unsent: list[int] = field(default_factory=list)

    def messages(self, thread: str) -> list[dict]:
        return self.threads[thread]["messages"]


def conversation(n: int, start: int = 1) -> list[dict]:
    """Mixed, repetitive history: many identical 'ok' messages on purpose."""
    lines = ["Selam, nasılsın?", "ok", "ok", "Yarın görüşelim mi?", "👍", "Toplantı saat 14:30'da, unutma lütfen",
             "ok", "Try again later", "Fotoğrafları gönderiyorum", "Teşekkürler!", "ok"]
    kinds = {7: "photo", 11: "video", 16: "reel", 19: "voice", 23: "post", 29: "other"}
    out = []
    for i in range(n):
        out.append({"id": start + i, "mine": (i * 7) % 5 in (0, 1, 3), "type": kinds.get(i % 31, "text"),
                    "text": lines[(i * 5 + i // 3) % len(lines)], "stamp": i % 12 == 0})
    return out


def demo_state() -> MockState:
    names = [("Elif Yıldız", "elif.yildiz", 64), ("Mert Şahin", "mertsahin", 180), ("İrem Çağlar", "iremcaglar", 25),
             ("Studio Öğle", "studio.ogle", 12), ("Deniz", "deniz.a", 8), ("Deniz", "deniz.b", 6)]
    names += [(f"Kişi {i}", f"kisi{i}", 5) for i in range(1, 21)]
    return MockState(threads={
        str(1000 + i): {"name": n, "username": u, "messages": conversation(c, (i + 1) * 10_000)}
        for i, (n, u, c) in enumerate(names)})


def create_mock(state: MockState | None = None) -> FastAPI:
    app = FastAPI(openapi_url=None)
    app.state.mock = state or demo_state()

    def mock() -> MockState:
        return app.state.mock

    @app.get("/direct/inbox/")
    @app.get("/direct/t/{thread}/")
    async def page(request: Request, thread: str = ""):
        if mock().challenge:
            return RedirectResponse(f"{request.scope['root_path']}/challenge/")
        if not mock().logged_in:
            return RedirectResponse(f"{request.scope['root_path']}/accounts/login/")
        html = PAGE.read_text(encoding="utf-8").replace("__ROOT__", request.scope["root_path"])
        return HTMLResponse(html.replace("__LANG__", mock().lang))

    @app.get("/accounts/login/")
    async def login():
        return HTMLResponse("<h1>Demo</h1><form><input name=username><input type=password></form>")

    @app.get("/challenge/")
    async def challenge():
        return HTMLResponse("<h1>Confirm it's you</h1>")

    @app.get("/_/config")
    async def config():
        m = mock()
        return {"threads": [{"id": k, "name": v["name"], "username": v["username"]} for k, v in m.threads.items()],
                **{k: getattr(m, k) for k in ("captcha", "broken", "header", "links", "virtual", "strange_dialog", "scroll_only",
                                              "wrong_header")},
                "no_unsend": list(m.no_unsend)}

    @app.get("/_/messages/{thread}")
    async def messages(thread: str, before: int = 1 << 60):
        m = mock()
        if thread not in m.threads:
            return {"items": [], "more": False}
        await asyncio.sleep(0.05)
        older = [x for x in m.messages(thread) if x["id"] < before]
        if m.stall and before != 1 << 60:
            return {"items": [], "more": True}
        return {"items": older[-m.batch:], "more": len(older) > m.batch}

    @app.post("/_/unsend/{thread}/{message}")
    async def unsend(thread: str, message: int):
        m = mock()
        await asyncio.sleep(0.05)
        if m.rate_limit_after is not None and len(m.unsent) >= m.rate_limit_after:
            return {"ok": False, "limited": True}
        row = next((x for x in m.messages(thread) if x["id"] == message), None)
        if not row or not row["mine"] or message in m.refuse:
            return {"ok": False}
        m.messages(thread).remove(row)
        m.unsent.append(message)
        return {"ok": True}

    return app
