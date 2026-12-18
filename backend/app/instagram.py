"""Drives the dedicated Chromium window through Instagram's normal interface.

Only mouse, keyboard and page navigation are used. Nothing here reads cookies
or tokens, calls private endpoints, or tries to hide that it is automation.
"""
from __future__ import annotations

import asyncio
import hashlib
import re
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Awaitable, Callable

from playwright.async_api import BrowserContext, Error as PWError, Page, Playwright, async_playwright
from playwright.async_api import TimeoutError as PWTimeout

from .config import Config
from .errors import AppError, StopRequested

DOM_JS = Path(__file__).with_name("dom.js").read_text(encoding="utf-8")
Checkpoint = Callable[[], Awaitable[None]]


def normalise(name: str) -> str:
    return re.sub(r"\s+", " ", name).strip().casefold()


def same_name(listed: str, header: list[str]) -> bool:
    """Does the open conversation's header carry the name from the chat list?"""
    want = normalise(listed)
    cut = want.rstrip("….").strip()
    truncated = want.endswith(("…", "...")) and len(cut) >= 5
    return any(normalise(h) == want or (truncated and normalise(h).startswith(cut)) for h in header)


class Instagram:
    def __init__(self, cfg: Config) -> None:
        self.cfg, self.t = cfg, cfg.timing
        self._pw: Playwright | None = None
        self._ctx: BrowserContext | None = None
        self._page: Page | None = None
        self.username: str | None = None

    # lifecycle ---------------------------------------------------------------
    @property
    def connected(self) -> bool:
        return self._ctx is not None and self._page is not None and not self._page.is_closed()

    async def connect(self) -> None:
        if self.connected:
            return
        await self.disconnect()
        self.cfg.profile_dir.mkdir(parents=True, exist_ok=True)
        try:
            self._pw = await async_playwright().start()
            self._ctx = await self._pw.chromium.launch_persistent_context(
                str(self.cfg.profile_dir), headless=self.cfg.headless, viewport={"width": 1280, "height": 820},
            )
        except PWError as exc:
            await self.disconnect()
            missing = "Executable doesn't exist" in str(exc)
            raise AppError("browser_not_installed" if missing else "browser_launch_failed", 500) from exc
        self._ctx.on("close", lambda *_: self._dropped())
        self._page = self._ctx.pages[0] if self._ctx.pages else await self._ctx.new_page()
        self._page.on("crash", lambda *_: self._dropped())
        await self.goto("/direct/inbox/")

    def _dropped(self) -> None:
        self._page = None

    async def disconnect(self) -> None:
        ctx, pw = self._ctx, self._pw
        self._ctx = self._page = self._pw = None
        self.username = None
        for closer in (ctx and ctx.close, pw and pw.stop):
            if closer:
                try:
                    await closer()
                except Exception:  # already gone; nothing left to release
                    pass

    @property
    def page(self) -> Page:
        if not self.connected:
            raise AppError("browser_closed" if self._ctx else "browser_not_connected")
        return self._page  # type: ignore[return-value]

    @asynccontextmanager
    async def guarded(self):
        """Translate Playwright failures into codes the UI can explain."""
        try:
            yield
        except (AppError, StopRequested):
            raise
        except PWError as exc:
            msg = str(exc)
            if not self.connected or "has been closed" in msg or "crashed" in msg:
                raise AppError("browser_closed") from exc
            if "net::ERR" in msg or "chrome-error" in msg:
                raise AppError("network_error") from exc
            raise AppError("interface_changed") from exc

    async def goto(self, path: str) -> None:
        async with self.guarded():
            try:
                await self.page.goto(self.cfg.base_url + path, wait_until="domcontentloaded",
                                     timeout=self.t.nav_timeout * 1000)
            except PWTimeout as exc:
                raise AppError("network_error") from exc

    async def _evaluate(self, call: str, arg: Any, as_handle: bool) -> Any:
        """Call a helper from dom.js, (re)installing it after a navigation."""
        async with self.guarded():
            for attempt in range(3):
                try:
                    await self.page.evaluate(DOM_JS)
                    expr = f"(a) => window.__idc.{call}(a)"
                    if as_handle:
                        return (await self.page.evaluate_handle(expr, arg)).as_element()
                    return await self.page.evaluate(expr, arg)
                except PWError as exc:
                    navigated = "context was destroyed" in str(exc) or "__idc" in str(exc)
                    if not navigated or attempt == 2:
                        raise
                    await asyncio.sleep(self.t.poll)

    async def js(self, call: str, arg: Any = None) -> Any:
        return await self._evaluate(call, arg, False)

    async def handle(self, call: str, arg: Any = None) -> Any:
        return await self._evaluate(call, arg, True)

    async def wait(self, call: str, good: Callable[[Any], bool], timeout: float | None = None) -> Any:
        end = time.monotonic() + (timeout or self.t.ui_timeout)
        while True:
            value = await self.js(call)
            if good(value) or time.monotonic() >= end:
                return value
            await asyncio.sleep(self.t.poll)

    # state ---------------------------------------------------------------------
    async def state(self) -> str:
        """logged_in | loading | login_required | challenge_required | captcha_required | rate_limited | network_error"""
        if self.page.url.startswith("chrome-error"):
            return "network_error"
        value = await self.js("pageState")
        if value == "logged_in" and not self.username:
            self.username = await self.js("ownUsername")
        return value

    async def require_ready(self) -> None:
        end = time.monotonic() + self.t.load_timeout
        while True:
            value = await self.state()
            if value == "logged_in":
                return
            if value != "loading":
                raise AppError(value)
            if time.monotonic() >= end:
                raise AppError("interface_changed")
            await asyncio.sleep(self.t.poll)

    async def _explain(self, fallback: str) -> AppError:
        state = await self.state()
        return AppError(fallback if state in ("logged_in", "loading") else state)

    async def show(self) -> None:
        async with self.guarded():
            await self.page.bring_to_front()

    # conversations -------------------------------------------------------------
    async def open_inbox(self) -> None:
        if not re.search(r"/direct/inbox/?$", self.page.url.split("?")[0]):
            await self.goto("/direct/inbox/")
        await self.require_ready()
        button = await self.handle("notNow")  # "Turn on notifications" prompt
        if button:
            async with self.guarded():
                await button.click()
        await self.wait("chats", lambda c: bool(c["rows"]), self.t.load_timeout)

    async def _wheel(self, view: dict, dy: float) -> None:
        async with self.guarded():
            await self.page.mouse.move(view["x"], view["y"])
            await self.page.mouse.wheel(0, dy)

    async def discover(self, checkpoint: Checkpoint, progress: Callable[[int], None]) -> list[dict]:
        await self.open_inbox()
        found: dict[str, dict] = {}
        idle = 0
        while True:
            await checkpoint()
            snap = await self.js("chats")
            before = len(found)
            counts: dict[str, int] = {}
            for row in snap["rows"]:
                ordinal = counts.get(row["name"], 0)
                counts[row["name"]] = ordinal + 1
                ident = row["thread_id"] or f"{row['name']}#{ordinal}"
                key = hashlib.sha256(ident.encode()).hexdigest()[:32]
                found.setdefault(key, {"key": key, "name": row["name"], "ordinal": ordinal,
                                       "thread_id": row["thread_id"], "position": len(found)})
            progress(len(found))
            idle = 0 if len(found) > before else idle + 1
            if not snap["view"] or (snap["atBottom"] and not snap["busy"] and idle >= self.t.top_confirm_rounds):
                return list(found.values())
            if idle > 40:
                raise AppError("interface_changed")
            await self._wheel(snap["view"], snap["view"]["height"] * 0.7)
            await asyncio.sleep(self.t.scroll_wait)

    async def open_conversation(self, conv: dict, checkpoint: Checkpoint) -> dict:
        """Open a conversation and prove it is the requested one. Returns thread id and username."""
        if conv["thread_id"]:
            await self.goto(f"/direct/t/{conv['thread_id']}/")
            await self.require_ready()
        else:
            await self.open_inbox()
            row = await self._find_chat(conv, checkpoint)
            async with self.guarded():
                await row.click()
        name = conv["display_name"]
        info = await self.wait(
            "threadInfo", lambda i: i["ready"] and bool(i["thread_id"]) and same_name(name, i["names"]),
            self.t.load_timeout)
        if not info["thread_id"] or not info["ready"]:
            raise await self._explain("conversation_not_found")
        if not same_name(name, info["names"]):
            raise AppError("conversation_mismatch", name=name)
        lang = await self.js("lang")
        if lang and lang[:2].lower() not in ("tr", "en"):  # menu words are only known in these two
            raise AppError("unsupported_language")
        return info

    async def _find_chat(self, conv: dict, checkpoint: Checkpoint) -> Any:
        idle, last = 0, None
        for _ in range(400):
            await checkpoint()
            snap = await self.js("chats")
            same = [r for r in snap["rows"] if r["name"] == conv["display_name"]]
            if len(same) > conv["ordinal"]:
                el = await self.handle("chatByUid", same[conv["ordinal"]]["uid"])
                if el:
                    return el
            seen = [r["uid"] for r in snap["rows"]]
            idle, last = (idle + 1 if seen == last else 0), seen
            if not snap["view"] or (snap["atBottom"] and idle >= self.t.top_confirm_rounds):
                break
            await self._wheel(snap["view"], snap["view"]["height"] * 0.7)
            await asyncio.sleep(self.t.scroll_wait)
        raise AppError("conversation_not_found", name=conv["display_name"])

    def require_thread(self, thread_id: str) -> None:
        m = re.search(r"/direct/t/([^/?]+)", self.page.url)
        if not m or m.group(1) != thread_id:
            raise AppError("thread_changed")

    # messages --------------------------------------------------------------------
    async def snapshot(self) -> dict:
        snap = await self.js("snapshot")
        if not snap["ok"]:
            raise await self._explain("interface_changed")
        return snap

    async def settled(self, wait_busy: bool = True) -> dict:
        """A snapshot taken once the list has stopped changing (and, by default, loading)."""
        end = time.monotonic() + self.t.load_timeout
        last = None
        while True:
            snap = await self.snapshot()
            sig = [(r["uid"], r["images"], len(r["texts"]), round(r["top"])) for r in snap["rows"]]
            if (sig == last and not (wait_busy and snap["busy"])) or time.monotonic() >= end:
                return snap
            last = sig
            await asyncio.sleep(self.t.settle / 2)

    async def scroll(self, snap: dict, older: bool) -> None:
        # A snapshot covers three screens either way, so both steps keep a wide overlap.
        # Going back down only passes loaded rows, so it can be quicker.
        await self._wheel(snap["view"], snap["view"]["height"] * (-0.6 if older else 2))
        await asyncio.sleep(self.t.scroll_wait)

    async def scroll_to_newest(self, checkpoint: Checkpoint) -> dict:
        for _ in range(2000):
            await checkpoint()
            snap = await self.settled()
            if snap["atBottom"]:
                return snap
            await self._wheel(snap["view"], snap["view"]["height"] * 4)
            await asyncio.sleep(self.t.poll)
        raise AppError("interface_changed")

    async def _escape(self) -> None:
        """Close an open menu or dialog without choosing anything."""
        for _ in range(4):
            if await self.js("menuState") == "none" and not await self.js("dialogCount"):
                return
            async with self.guarded():
                await self.page.keyboard.press("Escape")
            await asyncio.sleep(self.t.poll)
        raise AppError("unexpected_dialog")

    async def act_on_message(self, uid: int, thread_id: str, confirm: bool, unchanged: Callable[[dict], bool],
                             checkpoint: Checkpoint) -> str:
        """Open one message's menu and, if `confirm`, choose Unsend there.

        Returns 'done', or a reason code when this message must be left alone.
        'done' only means the click was made; the engine verifies the result.
        """
        self.require_thread(thread_id)
        if await self.js("dialogCount"):
            raise AppError("unexpected_dialog")
        row = await self.handle("rowByUid", uid)
        if not row:
            return "row_lost"
        click_ms = self.t.ui_timeout * 1000
        async with self.guarded():
            await row.scroll_into_view_if_needed(timeout=click_ms)
            raw = await self.js("readRow", uid)
            if not raw:
                return "row_lost"
            if not unchanged(raw):
                return "content_changed"
            await self.page.mouse.move(raw["cx"], raw["cy"], steps=3)
            button = None
            end = time.monotonic() + self.t.ui_timeout / 2
            while not button and time.monotonic() < end:
                button = await self.handle("optionsButton", uid)
                if not button:
                    await asyncio.sleep(self.t.poll)
            if not button:
                return "options_not_found"
            await button.click(timeout=click_ms)

            menu = await self.wait("menuState", lambda m: m != "none")
            if menu != "unsend":
                await self._escape()
                if menu == "many":
                    raise AppError("interface_changed")
                return "no_unsend_option" if menu == "other" else "menu_not_opened"
            if not confirm:
                await self._escape()
                return "done"

            try:
                await checkpoint()  # last chance for Pause or Stop
            except StopRequested:
                await self._escape()
                raise
            self.require_thread(thread_id)
            now = await self.js("readRow", uid)
            item = await self.handle("menuUnsend")
            if not now or not unchanged(now) or not item:
                await self._escape()
                return "content_changed"
            await item.click(timeout=click_ms)

            # Normally a confirmation dialog follows; sometimes the row just goes.
            end = time.monotonic() + self.t.ui_timeout
            found = "none"
            while time.monotonic() < end:
                found = await self.js("confirmState")
                if found == "ready":
                    ok = await self.handle("confirmButton")
                    if ok:
                        await ok.click(timeout=click_ms)
                        return "done"
                elif found == "none" and not await self.js("readRow", uid):
                    return "done"
                await asyncio.sleep(self.t.poll)
            if found == "unexpected":  # a dialog we do not recognise: never guess, leave it for the user
                raise AppError("unexpected_dialog")
            await self._escape()
            return "cancelled"
