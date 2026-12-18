"""API behaviour that needs no browser window."""
import json
import re
from pathlib import Path

from app import errors

SRC = Path(__file__).resolve().parents[2]


async def test_startup_and_defaults(h):
    assert (await h.ok("GET", "/api/health"))["ok"]
    s = await h.state()
    assert s["account"] == "disconnected" and s["job"] is None
    assert (await h.ok("GET", "/api/settings"))["language"] == "tr"


async def test_settings_persist_and_validate(h):
    await h.ok("PUT", "/api/settings", language="en", action_delay=9)
    got = await h.ok("GET", "/api/settings")
    assert (got["language"], got["action_delay"]) == ("en", 9)
    r = await h.http.put("/api/settings", json={"action_delay": 0.1})
    assert r.status_code == 422 and r.json()["error"] == {"code": "validation_error", "params": {"field": "action_delay"}}
    assert (await h.http.put("/api/settings", json={"fingerprint_salt": "x"})).status_code == 422


async def test_other_websites_cannot_drive_the_app(h):
    assert (await h.http.post("/api/browser/connect", headers={"x-idc": ""})).status_code == 403
    assert (await h.http.get("/api/state", headers={"host": "evil.example"})).status_code == 403


async def test_actions_without_prerequisites_explain_themselves(h):
    for path, body, code in [
        ("/api/conversations/discover", None, "browser_not_connected"),
        ("/api/conversations/99/select", None, "conversation_not_found"),
        ("/api/analysis/start", None, "conversation_not_selected"),
        ("/api/cleanup/prepare", {"types": ["text"]}, "conversation_not_selected"),
        ("/api/cleanup/start", {"token": "x"}, "browser_not_connected"),
        ("/api/job/pause", None, "no_job"),
    ]:
        r = await h.http.post(path, json=body)
        assert r.json()["error"]["code"] == code, path


def test_every_code_is_translated_in_both_languages():
    tr, en = (json.loads((SRC / f"frontend/src/i18n/{x}.json").read_text("utf-8")) for x in ("tr", "en"))
    for group, codes in [("errors", errors.ERROR_CODES), ("logs", errors.LOG_CODES), ("reasons", errors.REASON_CODES),
                         ("incomplete", errors.INCOMPLETE_CODES)]:
        for lang in (tr, en):
            assert codes <= set(lang[group]), codes - set(lang[group])


def test_backend_only_emits_registered_codes():
    code = "\n".join((SRC / f"backend/app/{f}.py").read_text("utf-8") for f in ("service", "instagram", "main"))
    logged = set(re.findall(r"""(?:db\.log|_log)\(\s*"(\w+)""", code))
    assert logged and logged <= errors.LOG_CODES
    assert set(re.findall(r'AppError\(\s*"(\w+)', code)) <= errors.ERROR_CODES
