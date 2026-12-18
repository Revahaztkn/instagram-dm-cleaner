"""Jobs: connect, discover, select, analyse, clean up. One at a time, never in parallel."""
from __future__ import annotations

import asyncio
import secrets
import time
from dataclasses import asdict, dataclass, field
from typing import Any, Awaitable, Callable

from .align import align, anchored, longest_run, prepend_older, removal_verdict
from .classifier import TYPES, Message, classify
from .config import Config
from .db import Database, now
from .errors import AppError, StopRequested
from .instagram import Instagram

DEFAULT_SETTINGS: dict[str, Any] = {
    "language": "tr",
    "action_delay": 4.0,  # fixed pause between messages, in seconds
    "max_per_run": 0,  # 0 = no limit
    "max_failures": 3,  # consecutive failures before stopping
}
TARGETABLE = "eligible=1 AND status IN ('pending','verified','failed')"
TICKET_SECONDS = 300
# The message itself cannot be unsent: move on, this is not a malfunction.
SKIP_REASONS = {"no_unsend_option", "content_changed"}


@dataclass
class Job:
    kind: str
    status: str = "running"  # running | paused | stopping | finished | stopped | failed
    phase: str = "starting"
    conversation_id: int | None = None
    session_id: int | None = None
    total: int = 0
    processed: int = 0
    counts: dict[str, int] = field(default_factory=dict)
    error: dict | None = None
    started_at: str = field(default_factory=now)
    finished_at: str | None = None


@dataclass
class Known:
    """A message from the analysis, followed on screen during a cleanup."""
    id: int
    fingerprint: str
    uid: int = -1


class Service:
    def __init__(self, cfg: Config) -> None:
        self.cfg = cfg
        self.db = Database(cfg.db_path)
        self.ig = Instagram(cfg)
        self.job: Job | None = None
        self.account = "disconnected"
        self.selected_id: int | None = None
        self._task: asyncio.Task | None = None
        self._monitor: asyncio.Task | None = None
        self._browser = asyncio.Lock()
        self._running = asyncio.Event()
        self._running.set()
        self._stop = False
        self._tickets: dict[str, dict] = {}
        if self.db.recovered_from:
            self.db.log("db_recovered", "warning", file=self.db.recovered_from)
        if self.db.interrupted:
            self.db.log("sessions_interrupted", "warning", count=self.db.interrupted)
        self.db.log("app_started")

    # settings ------------------------------------------------------------------
    @property
    def settings(self) -> dict[str, Any]:
        return {k: v if (s := self.db.get_setting(k)) is None else s for k, v in DEFAULT_SETTINGS.items()}

    def save_settings(self, values: dict[str, Any]) -> dict[str, Any]:
        self.db.set_settings(values)
        if set(values) - {"language"}:
            self.db.log("settings_saved")
        return self.settings

    # background state ------------------------------------------------------------
    async def start(self) -> None:
        self._monitor = asyncio.create_task(self._watch())

    async def close(self) -> None:
        if self._monitor:
            self._monitor.cancel()
        if self.busy:
            self.stop()
            await asyncio.wait([self._task], timeout=10)  # type: ignore[list-item]
        await self.ig.disconnect()
        self.db.close()

    async def _watch(self) -> None:
        while True:
            await asyncio.sleep(self.cfg.timing.monitor)
            if not self.busy:
                try:
                    await self.refresh_account()
                except Exception:  # the next tick looks again; jobs report their own errors
                    pass

    async def refresh_account(self) -> None:
        if self._browser.locked():
            return
        async with self._browser:
            if not self.ig.connected:
                state = "disconnected"
                if self.account != "disconnected":
                    self.db.log("browser_disconnected", "warning")
                    await self.ig.disconnect()
            else:
                try:
                    state = await self.ig.state()
                except AppError as exc:
                    state = "disconnected" if exc.code == "browser_closed" else exc.code
            self._set_account(state)

    def _set_account(self, state: str) -> None:
        if state == self.account:
            return
        if state == "logged_in":
            self.db.log("logged_in")
        elif state == "login_required":
            self.db.log("login_waiting")
        self.account = state

    # job control -------------------------------------------------------------------
    @property
    def busy(self) -> bool:
        return self._task is not None and not self._task.done()

    def require_idle(self) -> None:
        if self.busy:
            raise AppError("job_running")

    def launch(self, job: Job, work: Callable[[Job], Awaitable[None]]) -> Job:
        self.require_idle()
        self.job, self._stop = job, False
        self._running.set()
        self._task = asyncio.create_task(self._run(job, work))
        return job

    async def _run(self, job: Job, work: Callable[[Job], Awaitable[None]]) -> None:
        status, error = "finished", None
        try:
            async with self._browser:
                await work(job)
        except StopRequested:
            status = "stopped"
            self._log("job_stopped", "warning", job)
        except AppError as exc:
            status, error = "failed", {"code": exc.code, "params": exc.params}
            if exc.code in ("login_required", "challenge_required", "captcha_required", "rate_limited"):
                self.account = exc.code
            self._log("job_failed", "error", job, error=exc.code, **exc.params)
        except Exception as exc:
            status, error = "failed", {"code": "internal_error", "params": {"detail": type(exc).__name__}}
            self._log("job_failed", "error", job, error="internal_error", detail=type(exc).__name__)
        try:
            if job.session_id:
                self.db.update_session(
                    job.session_id, status=status, finished_at=now(), error_code=error and error["code"],
                    **{k: job.counts.get(k, 0) for k in ("succeeded", "skipped", "failed")})
        except AppError:
            error = error or {"code": "database_error", "params": {}}
            status = "failed"
        job.status, job.error, job.phase, job.finished_at = status, error, "done", now()

    def _log(self, code: str, level: str, job: Job, **params: Any) -> None:
        try:
            self.db.log(code, level, job.session_id, **params)
        except AppError:
            pass  # the job's own error already reports a database failure

    def pause(self) -> None:
        if not self.busy or self.job.status != "running":
            raise AppError("no_job")
        self._running.clear()
        self.job.status = "paused"
        self._log("job_paused", "info", self.job)

    def resume(self) -> None:
        if not self.busy or self.job.status != "paused":
            raise AppError("no_job")
        self.job.status = "running"
        self._running.set()
        self._log("job_resumed", "info", self.job)

    def stop(self) -> None:
        if not self.busy:
            raise AppError("no_job")
        self._stop = True
        self.job.status = "stopping"
        self._running.set()

    async def checkpoint(self) -> None:
        await self._running.wait()
        if self._stop:
            raise StopRequested

    async def _sleep(self, seconds: float) -> None:
        end = time.monotonic() + seconds
        while (left := end - time.monotonic()) > 0:
            await self.checkpoint()
            await asyncio.sleep(min(left, 0.2))

    # connection --------------------------------------------------------------------
    def connect(self) -> Job:
        async def work(job: Job) -> None:
            job.phase = "opening_browser"
            await self.ig.connect()
            self.db.log("browser_connected")
            end = time.monotonic() + self.cfg.timing.load_timeout
            while (state := await self.ig.state()) == "loading" and time.monotonic() < end:
                await asyncio.sleep(self.cfg.timing.poll)
            self._set_account(state)
        return self.launch(Job("connect"), work)

    async def disconnect(self) -> None:
        self.require_idle()
        async with self._browser:
            was = self.ig.connected
            await self.ig.disconnect()
            self.account = "disconnected"
            if was:
                self.db.log("browser_disconnected")

    def _need_browser(self) -> None:
        self.require_idle()
        if not self.ig.connected:
            raise AppError("browser_not_connected")

    # conversations ---------------------------------------------------------------------
    def conversation(self, conv_id: int | None) -> dict:
        if conv_id is None:
            raise AppError("conversation_not_selected")
        row = self.db.one("SELECT * FROM conversations WHERE id=?", (conv_id,))
        if not row:
            raise AppError("conversation_not_found", 404)
        return row

    def conversations(self, search: str = "") -> list[dict]:
        rows = self.db.all(
            """SELECT c.*, (SELECT COUNT(*) FROM conversations d WHERE d.display_name=c.display_name) > 1 AS duplicate
               FROM conversations c ORDER BY position, id""")
        want = search.strip().casefold()
        return [r for r in rows if want in r["display_name"].casefold() or want in (r["username"] or "").casefold()]

    def discover(self) -> Job:
        self._need_browser()

        async def work(job: Job) -> None:
            job.phase = "reading_chats"
            self.db.log("discovery_started")
            items = await self.ig.discover(self.checkpoint, lambda n: job.counts.update(conversations=n))
            self.db.upsert_conversations(items)
            self.db.log("discovery_finished", count=len(items))
        return self.launch(Job("discover"), work)

    def select(self, conv_id: int) -> Job:
        conv = self.conversation(conv_id)
        self._need_browser()

        async def work(job: Job) -> None:
            job.phase = "opening_chat"
            self.selected_id = None
            await self._open(conv)
            self.selected_id = conv_id
            self.db.log("conversation_selected", name=conv["display_name"])
            if any(c["id"] == conv_id and c["duplicate"] for c in self.conversations()):
                self.db.log("conversation_duplicate_name", "warning", name=conv["display_name"])
        return self.launch(Job("select", conversation_id=conv_id), work)

    async def _open(self, conv: dict) -> str:
        info = await self.ig.open_conversation(conv, self.checkpoint)
        self.db.run("UPDATE conversations SET thread_id=?, username=COALESCE(?, username) WHERE id=?",
                    (info["thread_id"], info["username"], conv["id"]))
        return info["thread_id"]

    # analysis ------------------------------------------------------------------------------
    def _classify(self, snap: dict) -> list[Message]:
        return [classify(r, self._salt, self.ig.username) for r in snap["rows"]]

    @property
    def _salt(self) -> str:
        if not hasattr(self, "_salt_value"):
            self._salt_value = self.db.get_setting("fingerprint_salt")
        return self._salt_value

    def analyse(self) -> Job:
        conv = self.conversation(self.selected_id)
        self._need_browser()
        job = Job("analysis", conversation_id=conv["id"])

        async def work(job: Job) -> None:
            job.session_id = self.db.create_session(conv["id"], "analysis")
            self._log("analysis_started", "info", job, name=conv["display_name"])
            known: list[Message] = []
            outcome: dict[str, Any] = {"reason": "error", "oldest": None}
            try:
                job.phase = "opening_chat"
                await self._open(conv)
                job.phase = "reading_history"
                await self._read_history(job, known, outcome)
            except StopRequested:
                outcome["reason"] = "stopped"
                raise
            finally:
                # Whatever was read is kept, and labelled honestly as partial.
                reason = outcome["reason"]
                self.db.save_messages(job.session_id, [
                    (i, m.fingerprint, m.owner, m.type, int(m.eligible), "pending" if m.eligible else "skipped", m.reason)
                    for i, m in enumerate(known)])
                self.db.update_session(job.session_id, history_complete=int(reason is None), incomplete_reason=reason,
                                       oldest_label=outcome["oldest"], target_count=job.counts.get("eligible", 0))
                self._log("history_incomplete" if reason else "history_complete", "warning" if reason else "info", job,
                          **({"reason": reason} if reason else {}), count=len(known))
            self._log("analysis_finished", "info", job, total=len(known), eligible=job.counts.get("eligible", 0))
        return self.launch(job, work)

    async def _read_history(self, job: Job, known: list[Message], outcome: dict[str, Any]) -> None:
        """Scroll from the newest message to the oldest, merging each overlapping screen."""
        t, idle, stall = self.cfg.timing, 0, 0
        snap = await self.ig.scroll_to_newest(self.checkpoint)
        while True:
            await self.checkpoint()
            added = prepend_older(known, self._classify(snap))
            if added is None:
                for _ in range(200):  # jumped too far: go back down until the overlap is found again
                    await self.checkpoint()
                    await self.ig.scroll(snap, older=False)
                    snap = await self.ig.settled()
                    added = prepend_older(known, self._classify(snap))
                    if added is not None or snap["atBottom"]:
                        break
                if added is None:
                    outcome["reason"] = "gap"
                    return
            if snap["labels"]:
                outcome["oldest"] = snap["labels"][0]
            outgoing = sum(m.owner == "outgoing" for m in known)
            eligible = sum(m.eligible for m in known)
            job.counts.update(discovered=len(known), outgoing=outgoing, eligible=eligible, skipped=sum(not m.eligible and m.owner != "incoming" for m in known))

            if snap["atTop"] and not snap["busy"]:
                idle = 0 if added else idle + 1
                if snap["header"] and idle >= 1:  # the profile card marks the beginning of the chat
                    outcome["reason"] = None
                    return
                if idle >= t.top_confirm_rounds:
                    outcome["reason"] = "top_unconfirmed"
                    return
            stall = 0 if added else stall + 1
            if stall > 60:
                outcome["reason"] = "load_stalled"
                return
            await self.ig.scroll(snap, older=True)
            snap = await self.ig.settled()

    def latest_analysis(self, conv_id: int) -> dict | None:
        """Most recent analysis that can be acted on. An analysis that failed part-way cannot."""
        return self.db.one(
            """SELECT * FROM sessions WHERE conversation_id=? AND kind='analysis' AND status IN ('finished','stopped')
               ORDER BY id DESC LIMIT 1""", (conv_id,))

    def summary(self, analysis: dict) -> dict:
        rows = self.db.all(
            "SELECT owner, type, eligible, status, reason, COUNT(*) AS n FROM messages WHERE session_id=? GROUP BY 1,2,3,4,5",
            (analysis["id"],))
        out: dict[str, Any] = {
            "session": analysis, "discovered": 0, "outgoing": 0, "incoming": 0, "ambiguous": 0, "eligible": 0,
            "unsent": 0, "skipped": 0, "failed": 0, "reasons": {},
            "types": {t: {"outgoing": 0, "incoming": 0, "eligible": 0, "unsent": 0} for t in TYPES}}
        for r in rows:
            n, kind = r["n"], out["types"][r["type"]]
            out["discovered"] += n
            out[r["owner"]] += n
            if r["owner"] in kind:
                kind[r["owner"]] += n
            if r["eligible"] and r["status"] in ("pending", "verified", "failed"):
                out["eligible"] += n
                kind["eligible"] += n
            if r["status"] == "unsent":
                out["unsent"] += n
                kind["unsent"] += n
            if r["status"] in ("skipped", "failed") and r["owner"] != "incoming":
                out[r["status"]] += n
            if r["reason"]:
                out["reasons"][r["reason"]] = out["reasons"].get(r["reason"], 0) + n
        return out

    # cleanup ---------------------------------------------------------------------------------
    def _targets(self, analysis_id: int, types: list[str]) -> list[int]:
        """Newest first."""
        marks = ",".join("?" * len(types))
        limit = int(self.settings["max_per_run"]) or -1
        rows = self.db.all(
            f"SELECT id FROM messages WHERE session_id=? AND {TARGETABLE} AND type IN ({marks}) ORDER BY position DESC LIMIT ?",
            (analysis_id, *types, limit))
        return [r["id"] for r in rows]

    def prepare(self, types: list[str]) -> dict:
        """What would be processed, plus a short-lived single-use ticket to start it."""
        self.require_idle()
        conv = self.conversation(self.selected_id)
        analysis = self.latest_analysis(conv["id"])
        if not analysis:
            raise AppError("no_analysis")
        targets = self._targets(analysis["id"], types)
        if not targets:
            raise AppError("nothing_eligible")
        token = secrets.token_urlsafe(24)
        self._tickets = {token: {"conv": conv["id"], "analysis": analysis["id"], "types": types, "count": len(targets),
                                 "expires": time.monotonic() + TICKET_SECONDS}}
        return {"token": token, "count": len(targets), "conversation": conv,
                "history_complete": bool(analysis["history_complete"])}

    def cleanup(self, token: str, dry_run: bool = True, confirm_count: int | None = None) -> Job:
        self._need_browser()
        ticket = self._tickets.get(token)
        if not ticket or ticket["expires"] < time.monotonic() or ticket["conv"] != self.selected_id:
            raise AppError("confirmation_invalid")
        targets = self._targets(ticket["analysis"], ticket["types"])
        if len(targets) != ticket["count"] or (not dry_run and confirm_count != ticket["count"]):
            raise AppError("confirmation_invalid")
        conv = self.conversation(ticket["conv"])
        self._tickets.clear()
        kind = "dry_run" if dry_run else "unsend"
        job = Job(kind, conversation_id=conv["id"], total=len(targets),
                  counts={"succeeded": 0, "skipped": 0, "failed": 0})

        async def work(job: Job) -> None:
            job.session_id = self.db.create_session(conv["id"], kind, ticket["analysis"], len(targets))
            self._log("cleanup_started", "info", job, mode=kind, count=len(targets), name=conv["display_name"])
            await self._process(job, conv, ticket["analysis"], set(targets), real=not dry_run)
            self._log("cleanup_finished", "info", job, mode=kind, **job.counts)
        return self.launch(job, work)

    async def _process(self, job: Job, conv: dict, analysis_id: int, pending: set[int], real: bool) -> None:
        """Walk from newest to oldest. Each target is acted on only while it is matched on screen."""
        t, cfg = self.cfg.timing, self.settings
        known = [Known(r["id"], r["fingerprint"]) for r in self.db.all(
            "SELECT id, fingerprint FROM messages WHERE session_id=? AND status!='unsent' ORDER BY position", (analysis_id,))]
        job.phase = "opening_chat"
        thread_id = await self._open(conv)
        await self.ig.scroll_to_newest(self.checkpoint)
        job.phase = "unsending" if real else "checking"
        near: int | None = None
        misses = idle = stall = streak = reloads = back = lost = 0

        while pending:
            await self.checkpoint()
            self.ig.require_thread(thread_id)
            snap = await self.ig.settled(wait_busy=False)
            screen = self._classify(snap)
            mapping = align(screen, known, near)
            solid = anchored(screen, known) or longest_run(mapping) >= min(6, len(screen), len(known))
            if mapping and solid:
                misses = 0
                # ids belong to the current screen only; stale ones must not anchor later looks
                for i, j in mapping.items():
                    known[j].uid = screen[i].uid
                near = min(mapping.values())
                hit = next((i for i in sorted(mapping, reverse=True) if known[mapping[i]].id in pending), None)
                if hit is not None:
                    target = known[mapping[hit]]
                    ok = await self._one(job, screen, hit, target, thread_id, real)
                    pending.discard(target.id)
                    job.processed += 1
                    if ok is True and real:
                        known.remove(target)
                    streak = streak + 1 if ok is False else 0
                    if streak >= int(cfg["max_failures"]):
                        raise AppError("too_many_failures", count=streak)
                    idle = stall = reloads = 0
                    if pending:
                        delay = float(cfg["action_delay"])
                        await self._sleep(delay if real else min(delay, 0.5))
                    continue
                # Loading older messages can make the list jump, so look at what was passed over.
                last = max(mapping.values())
                waiting = [j for j, k in enumerate(known) if k.id in pending]
                newer = [j for j in waiting if j > last]
                if newer and not snap["atBottom"] and back < 400:
                    back += 1
                    await self.ig.scroll(snap, older=False)
                    continue
                for j in waiting:
                    if j > near:  # its neighbours are on screen and it is not
                        pending.discard(known[j].id)
                        lost += 1
                if not pending:
                    break
            else:
                misses += 1
                if misses > 12:
                    raise AppError("history_changed")
            if snap["atTop"] and not snap["busy"]:
                idle += 1
                if idle >= t.top_confirm_rounds:
                    break
            stall = stall + 1 if snap["atTop"] else 0
            if stall > t.top_confirm_rounds + 3:
                # Emptied screens can become too short to scroll, so older messages never load.
                # Opening the conversation again makes Instagram fill the screen.
                if reloads >= 2:
                    break
                reloads, stall, near = reloads + 1, 0, None
                for k in known:
                    k.uid = -1
                await self._open(conv)
                await self.ig.scroll_to_newest(self.checkpoint)
                continue
            await self.ig.scroll(snap, older=True)

        if near is None and pending:
            raise AppError("history_changed")
        lost += len(pending)
        if lost:
            job.counts["skipped"] += lost
            self._log("targets_not_found", "warning", job, count=lost)
        if int(cfg["max_per_run"]) and job.total == int(cfg["max_per_run"]):
            self._log("limit_reached", "info", job, count=job.total)

    async def _one(self, job: Job, screen: list[Message], index: int, target: Known, thread_id: str,
                   real: bool) -> bool | None:
        """True = done, None = skipped, False = failed."""
        kind = screen[index].type

        def unchanged(raw: dict) -> bool:
            m = classify(raw, self._salt, self.ig.username)
            return m.owner == "outgoing" and m.eligible and m.fingerprint == target.fingerprint

        result = await self.ig.act_on_message(screen[index].uid, thread_id, real, unchanged, self.checkpoint)
        if result == "done" and real:
            try:
                result = await self._verify(screen, index)
            except AppError:
                # The click went out but the outcome is unknown: say so instead of guessing.
                self.db.set_message(target.id, "failed", "unverified")
                job.counts["failed"] += 1
                self._log("message_failed", "error", job, type=kind, reason="unverified")
                raise
        if result == "done":
            self.db.set_message(target.id, "unsent" if real else "verified")
            job.counts["succeeded"] += 1
            self._log("message_unsent" if real else "message_verified", "success", job, type=kind)
            return True
        if result in SKIP_REASONS:
            self.db.set_message(target.id, "skipped", result)
            job.counts["skipped"] += 1
            self._log("message_skipped", "warning", job, type=kind, reason=result)
            return None
        self.db.set_message(target.id, "failed", result)
        job.counts["failed"] += 1
        self._log("message_failed", "error", job, type=kind, reason=result)
        return False

    async def _verify(self, before: list[Message], index: int) -> str:
        """Success needs the row gone in two looks in a row: Instagram puts it back when the server refuses."""
        t = self.cfg.timing
        end = time.monotonic() + t.verify_timeout
        gone = 0
        while True:
            await asyncio.sleep(t.settle)
            state = await self.ig.state()
            verdict = removal_verdict(before, index, self._classify(await self.ig.snapshot()))
            gone = gone + 1 if verdict == "gone" else 0
            if gone >= 2:
                return "done"
            if state not in ("logged_in", "loading"):
                raise AppError(state)
            if time.monotonic() >= end:
                return "still_present" if verdict == "present" else "unverified"

    # reading ------------------------------------------------------------------------------------
    def snapshot(self) -> dict:
        conv = self.db.one("SELECT * FROM conversations WHERE id=?", (self.selected_id,)) if self.selected_id else None
        analysis = self.latest_analysis(conv["id"]) if conv else None
        return {"demo": self.cfg.demo, "account": self.account if self.ig.connected else "disconnected",
                "username": self.ig.username, "conversation": conv, "job": asdict(self.job) if self.job else None,
                "analysis": self.summary(analysis) if analysis else None}

    def clear_history(self) -> None:
        self.require_idle()
        self._tickets.clear()
        with self.db.tx() as c:
            c.execute("DELETE FROM logs")
            c.execute("DELETE FROM sessions")
        self.job = None
        self.db.log("history_cleared")
