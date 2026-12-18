"""HTTP API and static dashboard, bound to 127.0.0.1 only."""
from __future__ import annotations

import json
import socket
import sys
import threading
import time
import webbrowser
from contextlib import asynccontextmanager
from typing import Literal
from urllib.request import urlopen

from fastapi import FastAPI, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field

from .config import HOST, ROOT, Config
from .errors import AppError
from .service import Job, Service

DIST = ROOT / "frontend" / "dist"
MessageType = Literal["text", "photo", "video", "post", "reel", "voice", "other"]


class SettingsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    language: Literal["tr", "en"] | None = None
    action_delay: float | None = Field(None, ge=2, le=120)
    max_per_run: int | None = Field(None, ge=0, le=100_000)
    max_failures: int | None = Field(None, ge=1, le=20)


class PrepareIn(BaseModel):
    types: list[MessageType] = Field(min_length=1)


class CleanupIn(BaseModel):
    token: str
    dry_run: bool = True
    confirm_count: int | None = None


def _error(code: str, status: int, **params) -> JSONResponse:
    return JSONResponse({"error": {"code": code, "params": params}}, status)


def create_app(cfg: Config | None = None, mock=None) -> FastAPI:
    cfg = cfg or Config.from_env()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.service = Service(cfg)
        await app.state.service.start()
        yield
        await app.state.service.close()

    app = FastAPI(title="Instagram DM Cleaner", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)

    def svc() -> Service:
        return app.state.service

    def job(j: Job) -> dict:
        return {"kind": j.kind, "status": j.status}

    @app.middleware("http")
    async def local_only(request: Request, call_next):
        """Other websites open in the user's browser must not be able to drive this app."""
        host = (request.headers.get("host") or "").rsplit(":", 1)[0]
        if host not in (HOST, "localhost"):
            return _error("forbidden", 403)
        if request.url.path.startswith("/api/") and request.method != "GET" and request.headers.get("x-idc") != "1":
            return _error("forbidden", 403)  # a custom header cannot be sent cross-site without CORS consent
        return await call_next(request)

    @app.exception_handler(AppError)
    async def on_app_error(_: Request, exc: AppError):
        return _error(exc.code, exc.status, **exc.params)

    @app.exception_handler(RequestValidationError)
    async def on_invalid(_: Request, exc: RequestValidationError):
        return _error("validation_error", 422, field=str(exc.errors()[0]["loc"][-1]))

    @app.exception_handler(Exception)
    async def on_crash(_: Request, exc: Exception):
        return _error("internal_error", 500, detail=type(exc).__name__)

    @app.get("/api/health")
    async def health():
        return {"ok": True, "app": "instagram-dm-cleaner", "dashboard": (DIST / "index.html").exists()}

    @app.get("/api/state")
    async def state():
        return svc().snapshot()

    @app.post("/api/browser/connect")
    async def connect():
        return job(svc().connect())

    @app.post("/api/browser/disconnect")
    async def disconnect():
        await svc().disconnect()
        return {"ok": True}

    @app.post("/api/browser/show")
    async def show():
        await svc().ig.show()
        return {"ok": True}

    @app.get("/api/conversations")
    async def conversations(search: str = ""):
        return svc().conversations(search)

    @app.post("/api/conversations/discover")
    async def discover():
        return job(svc().discover())

    @app.post("/api/conversations/{conv_id}/select")
    async def select(conv_id: int):
        return job(svc().select(conv_id))

    @app.post("/api/analysis/start")
    async def analysis():
        return job(svc().analyse())

    @app.get("/api/analysis/{session_id}/strip")
    async def strip(session_id: int):
        """Compact per-message data for the conversation strip, oldest first."""
        rows = svc().db.all("SELECT owner, type, eligible, status FROM messages WHERE session_id=? ORDER BY position",
                            (session_id,))
        return [[r["owner"][0], r["type"], r["eligible"], r["status"]] for r in rows]

    @app.get("/api/analysis/{session_id}/messages")
    async def messages(session_id: int, owner: Literal["", "outgoing", "incoming", "ambiguous"] = "", type: str = "",
                       status: str = "", page: int = Query(0, ge=0), size: int = Query(50, ge=1, le=200)):
        where, args = "session_id=?", [session_id]
        for col, value in (("owner", owner), ("type", type), ("status", status)):
            if value:
                where += f" AND {col}=?"
                args.append(value)
        db = svc().db
        total = db.one(f"SELECT COUNT(*) AS n FROM messages WHERE {where}", args)["n"]
        items = db.all(f"SELECT id, position, owner, type, eligible, status, reason FROM messages WHERE {where} "
                       "ORDER BY position DESC LIMIT ? OFFSET ?", (*args, size, page * size))
        return {"total": total, "items": items}

    @app.post("/api/cleanup/prepare")
    async def prepare(body: PrepareIn):
        return svc().prepare(list(dict.fromkeys(body.types)))

    @app.post("/api/cleanup/start")
    async def cleanup(body: CleanupIn):
        return job(svc().cleanup(body.token, body.dry_run, body.confirm_count))

    @app.post("/api/job/{action}")
    async def control(action: Literal["pause", "resume", "stop"]):
        getattr(svc(), action)()
        return {"ok": True}

    @app.get("/api/sessions")
    async def sessions():
        return svc().db.all("""SELECT s.*, c.display_name FROM sessions s JOIN conversations c ON c.id=s.conversation_id
                               ORDER BY s.id DESC LIMIT 200""")

    @app.get("/api/logs")
    async def logs(session_id: int | None = None, level: str = "", before: int | None = None,
                   size: int = Query(100, ge=1, le=500)):
        where, args = "1=1", []
        for clause, value in (("session_id=?", session_id), ("level=?", level or None), ("id<?", before)):
            if value is not None:
                where += f" AND {clause}"
                args.append(value)
        rows = svc().db.all(f"SELECT * FROM logs WHERE {where} ORDER BY id DESC LIMIT ?", (*args, size))
        return [{**r, "params": json.loads(r["params"])} for r in rows]

    @app.post("/api/history/clear")
    async def clear():
        svc().clear_history()
        return {"ok": True}

    @app.get("/api/settings")
    async def get_settings():
        return svc().settings

    @app.put("/api/settings")
    async def put_settings(body: SettingsIn):
        return svc().save_settings(body.model_dump(exclude_none=True))

    if cfg.demo:
        from .mock_instagram import create_mock
        app.mount("/mock", create_mock(mock))

    if (DIST / "index.html").exists():
        app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")

        @app.get("/{path:path}")
        async def dashboard(path: str):
            if path.startswith("api/"):
                return _error("validation_error", 404, field=path)
            return FileResponse(DIST / "index.html", headers={"Cache-Control": "no-cache"})
    return app


def _health(url: str) -> bool:
    try:
        with urlopen(f"{url}/api/health", timeout=1) as r:
            return json.load(r).get("app") == "instagram-dm-cleaner"
    except (OSError, ValueError):
        return False


def _open_when_ready(url: str) -> None:
    for _ in range(120):
        if _health(url):
            webbrowser.open(url)
            return
        time.sleep(0.25)


def main() -> int:
    import uvicorn

    cfg = Config.from_env()
    url = f"http://{HOST}:{cfg.port}"
    show = "--open" in sys.argv
    if _health(url):
        print(f"Uygulama zaten açık / Already running: {url}")
        if show:
            webbrowser.open(url)
        return 0
    with socket.socket() as probe:
        if probe.connect_ex((HOST, cfg.port)) == 0:
            print(f"{cfg.port} numaralı bağlantı noktası başka bir programca kullanılıyor. IDC_PORT ile değiştirin.\n"
                  f"Port {cfg.port} is used by another program. Set IDC_PORT to change it.")
            return 1
    if show:
        threading.Thread(target=_open_when_ready, args=(url,), daemon=True).start()
    print(f"{url}\nDurdurmak için Ctrl+C / Press Ctrl+C to stop")
    uvicorn.run(create_app(cfg), host=HOST, port=cfg.port, log_level="warning", timeout_graceful_shutdown=5)
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    sys.exit(main())
