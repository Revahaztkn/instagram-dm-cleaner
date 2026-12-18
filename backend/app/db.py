"""SQLite storage. Message bodies, passwords, cookies and tokens are never written here.

A message is represented by a keyed hash (see classifier.fingerprint), its
direction, its type and what happened to it.
"""
from __future__ import annotations

import json
import secrets
import sqlite3
import threading
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Iterator

from .errors import AppError

SCHEMA_VERSION = 1
SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS conversations (
  id INTEGER PRIMARY KEY,
  conv_key TEXT NOT NULL UNIQUE,
  display_name TEXT NOT NULL,
  ordinal INTEGER NOT NULL DEFAULT 0,
  username TEXT,
  thread_id TEXT,
  position INTEGER NOT NULL DEFAULT 0,
  last_seen_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions (
  id INTEGER PRIMARY KEY,
  conversation_id INTEGER NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
  kind TEXT NOT NULL CHECK (kind IN ('analysis','dry_run','unsend')),
  source_id INTEGER REFERENCES sessions(id) ON DELETE SET NULL,
  status TEXT NOT NULL,
  target_count INTEGER NOT NULL DEFAULT 0,
  succeeded INTEGER NOT NULL DEFAULT 0,
  skipped INTEGER NOT NULL DEFAULT 0,
  failed INTEGER NOT NULL DEFAULT 0,
  history_complete INTEGER,
  incomplete_reason TEXT,
  oldest_label TEXT,
  error_code TEXT,
  started_at TEXT NOT NULL,
  finished_at TEXT
);
CREATE TABLE IF NOT EXISTS messages (
  id INTEGER PRIMARY KEY,
  session_id INTEGER NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
  position INTEGER NOT NULL,
  fingerprint TEXT NOT NULL,
  owner TEXT NOT NULL CHECK (owner IN ('outgoing','incoming','ambiguous')),
  type TEXT NOT NULL,
  eligible INTEGER NOT NULL,
  status TEXT NOT NULL,
  reason TEXT
);
CREATE INDEX IF NOT EXISTS ix_messages_session ON messages(session_id, position);
CREATE TABLE IF NOT EXISTS logs (
  id INTEGER PRIMARY KEY,
  session_id INTEGER REFERENCES sessions(id) ON DELETE CASCADE,
  ts TEXT NOT NULL,
  level TEXT NOT NULL,
  code TEXT NOT NULL,
  params TEXT NOT NULL DEFAULT '{}'
);
"""


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Database:
    def __init__(self, path: Path) -> None:
        self.path = path
        self._lock = threading.RLock()
        self.recovered_from: str | None = None
        self.interrupted = 0
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            self._open()
        except sqlite3.DatabaseError:
            self._quarantine()
            self._open()
        with self.tx() as c:
            cur = c.execute(
                "UPDATE sessions SET status='interrupted', finished_at=? WHERE status IN ('running','paused')", (now(),)
            )
            self.interrupted = cur.rowcount
        if self.get_setting("fingerprint_salt") is None:
            self.set_settings({"fingerprint_salt": secrets.token_hex(32)})

    def _open(self) -> None:
        self.conn = sqlite3.connect(self.path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        try:
            ok = self.conn.execute("PRAGMA quick_check").fetchone()[0]
            if ok != "ok":
                raise sqlite3.DatabaseError(ok)
            self.conn.execute("PRAGMA journal_mode=WAL")
            self.conn.execute("PRAGMA foreign_keys=ON")
            self.conn.executescript(SCHEMA)
            self.conn.execute(f"PRAGMA user_version={SCHEMA_VERSION}")
            self.conn.commit()
        except sqlite3.DatabaseError:
            self.conn.close()
            raise

    def _quarantine(self) -> None:
        """Keep the damaged file for inspection and start a clean one."""
        target = self.path.with_name(f"{self.path.stem}.corrupt-{int(time.time())}{self.path.suffix}")
        self.path.replace(target)
        for suffix in ("-wal", "-shm"):
            Path(str(self.path) + suffix).unlink(missing_ok=True)
        self.recovered_from = target.name

    def close(self) -> None:
        with self._lock:
            self.conn.close()

    @contextmanager
    def tx(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            try:
                yield self.conn
                self.conn.commit()
            except sqlite3.Error as exc:
                try:
                    self.conn.rollback()
                except sqlite3.Error:
                    pass
                raise AppError("database_error", 500) from exc
            except BaseException:
                self.conn.rollback()
                raise

    def all(self, sql: str, args: Iterable[Any] = ()) -> list[dict]:
        with self.tx() as c:
            return [dict(r) for r in c.execute(sql, tuple(args)).fetchall()]

    def one(self, sql: str, args: Iterable[Any] = ()) -> dict | None:
        rows = self.all(sql, args)
        return rows[0] if rows else None

    def run(self, sql: str, args: Iterable[Any] = ()) -> int:
        with self.tx() as c:
            return c.execute(sql, tuple(args)).lastrowid or 0

    # settings -----------------------------------------------------------
    def get_setting(self, key: str) -> Any:
        row = self.one("SELECT value FROM settings WHERE key=?", (key,))
        return json.loads(row["value"]) if row else None

    def set_settings(self, values: dict[str, Any]) -> None:
        with self.tx() as c:
            c.executemany(
                "INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                [(k, json.dumps(v)) for k, v in values.items()],
            )

    # conversations --------------------------------------------------------
    def upsert_conversations(self, items: list[dict]) -> None:
        with self.tx() as c:
            c.executemany(
                """INSERT INTO conversations(conv_key,display_name,ordinal,thread_id,position,last_seen_at)
                   VALUES(:key,:name,:ordinal,:thread_id,:position,:ts)
                   ON CONFLICT(conv_key) DO UPDATE SET display_name=excluded.display_name,
                     thread_id=COALESCE(excluded.thread_id, thread_id),
                     position=excluded.position, last_seen_at=excluded.last_seen_at""",
                [{**i, "ts": now()} for i in items],
            )

    # sessions ---------------------------------------------------------------
    def create_session(self, conversation_id: int, kind: str, source_id: int | None = None, targets: int = 0) -> int:
        return self.run(
            "INSERT INTO sessions(conversation_id,kind,source_id,status,target_count,started_at) VALUES(?,?,?,'running',?,?)",
            (conversation_id, kind, source_id, targets, now()),
        )

    def update_session(self, session_id: int, **values: Any) -> None:
        cols = ", ".join(f"{k}=?" for k in values)
        self.run(f"UPDATE sessions SET {cols} WHERE id=?", (*values.values(), session_id))

    def save_messages(self, session_id: int, rows: list[tuple]) -> None:
        with self.tx() as c:
            c.execute("DELETE FROM messages WHERE session_id=?", (session_id,))
            c.executemany(
                "INSERT INTO messages(session_id,position,fingerprint,owner,type,eligible,status,reason) VALUES(?,?,?,?,?,?,?,?)",
                [(session_id, *r) for r in rows],
            )

    def set_message(self, message_id: int, status: str, reason: str | None = None) -> None:
        self.run("UPDATE messages SET status=?, reason=? WHERE id=?", (status, reason, message_id))

    # logs -------------------------------------------------------------------
    def log(self, code: str, level: str = "info", session_id: int | None = None, **params: Any) -> None:
        self.run(
            "INSERT INTO logs(session_id,ts,level,code,params) VALUES(?,?,?,?,?)",
            (session_id, now(), level, code, json.dumps(params, ensure_ascii=False)),
        )
