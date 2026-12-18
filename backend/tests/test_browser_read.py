"""Connection, conversation list and history reading against the mock page."""
import asyncio
from contextlib import suppress

import pytest

from app.mock_instagram import conversation


async def test_discovery_search_and_identification(h, mock):
    conv = await h.open("Çağrı Işık")
    rows = await h.ok("GET", "/api/conversations")
    assert len(rows) == len(mock.threads)
    assert [r["display_name"] for r in await h.ok("GET", "/api/conversations?search=IŞIK")] in ([], ["Çağrı Işık"])
    assert [r["display_name"] for r in await h.ok("GET", "/api/conversations?search=çağ")] == ["Çağrı Işık"]
    s = await h.state()
    assert s["account"] == "logged_in" and s["username"] == "ben.demo"
    assert s["conversation"]["id"] == conv["id"]
    assert (s["conversation"]["thread_id"], s["conversation"]["username"]) == ("72", "cagri")


async def test_two_chats_with_the_same_name_stay_apart(h):
    await h.open("Deniz")
    both = [c for c in await h.ok("GET", "/api/conversations") if c["display_name"] == "Deniz"]
    assert len(both) == 2 and all(c["duplicate"] for c in both)
    for c in both:
        await h.done("POST", f"/api/conversations/{c['id']}/select")
    got = {c["thread_id"] for c in await h.ok("GET", "/api/conversations") if c["display_name"] == "Deniz"}
    assert got == {"73", "74"}
    assert "conversation_duplicate_name" in await h.codes()


@pytest.mark.parametrize("lang, links, virtual", [("tr", False, False), ("en", True, True)])
async def test_full_history_matches_the_truth(h, mock, lang, links, virtual):
    mock.lang, mock.links, mock.virtual = lang, links, virtual
    truth = list(mock.messages("71"))
    await h.open("Ada")
    job, a = await h.analyse()
    assert job["status"] == "finished", job
    assert a["session"]["history_complete"] == 1 and a["session"]["oldest_label"]
    rows = h.service.db.all("SELECT owner, type FROM messages ORDER BY position")
    assert [(r["owner"], r["type"]) for r in rows] == [("outgoing" if m["mine"] else "incoming", m["type"]) for m in truth]
    assert a["eligible"] == a["outgoing"] == sum(m["mine"] for m in truth)
    assert mock.unsent == []


async def test_jump_caused_by_fast_loading(h, mock):
    """Regression: at realistic speed everything loads during one scroll and the list jumps."""
    h.service.cfg.timing.scroll_wait = 0.8
    mock.threads["71"]["messages"] = conversation(64, 100)
    await h.open("Ada")
    _, a = await h.analyse()
    assert a["discovered"] == 64 and a["session"]["history_complete"] == 1


async def test_incomplete_history_is_reported(h, mock):
    mock.stall = True
    h.service.cfg.timing.load_timeout = 0.3
    await h.open("Ada")
    _, a = await h.analyse()
    assert a["session"]["history_complete"] == 0
    assert a["session"]["incomplete_reason"] == "load_stalled"
    assert a["discovered"] == 20


async def test_top_without_profile_card_is_unconfirmed(h, mock):
    mock.header = False
    await h.open("Çağrı Işık")
    _, a = await h.analyse()
    assert a["session"]["incomplete_reason"] == "top_unconfirmed" and a["discovered"] == 6


async def test_login_is_waited_for_and_detected(h, mock):
    mock.logged_in = False
    await h.done("POST", "/api/browser/connect")
    assert (await h.state())["account"] == "login_required"
    job = await h.done("POST", "/api/conversations/discover")
    assert job["error"]["code"] == "login_required"
    mock.logged_in = True
    await h.service.ig.goto("/direct/inbox/")
    for _ in range(60):
        if (await h.state())["account"] == "logged_in":
            break
        await asyncio.sleep(0.05)
    assert (await h.state())["account"] == "logged_in"


@pytest.mark.parametrize("flag, code", [
    ("challenge", "challenge_required"), ("captcha", "captcha_required"), ("broken", "conversation_not_found"),
    ("wrong_header", "conversation_mismatch"), ("logged_in", "login_required")])
async def test_blocking_states_stop_the_analysis(h, mock, flag, code):
    await h.open("Ada")
    setattr(mock, flag, flag != "logged_in")
    job, _ = await h.analyse()
    assert job["status"] == "failed" and job["error"]["code"] == code


async def test_interface_change_during_the_scan(h):
    await h.open("Ada")
    await h.ok("POST", "/api/analysis/start")
    while (await h.state())["job"]["phase"] != "reading_history":
        await asyncio.sleep(0.02)
    await h.service.ig.page.evaluate("document.querySelector('[data-pagelet]').removeAttribute('data-pagelet')")
    assert (await h.until("finished", "failed"))["error"]["code"] == "interface_changed"


async def test_unsupported_interface_language(h, mock):
    await h.open("Ada")
    mock.lang = "de"
    job, _ = await h.analyse()
    assert job["error"]["code"] == "unsupported_language"


async def test_missing_conversation(h, mock):
    await h.open("Ada")
    conv = next(c for c in await h.ok("GET", "/api/conversations") if c["display_name"] == "Çağrı Işık")
    del mock.threads["72"]
    job = await h.done("POST", f"/api/conversations/{conv['id']}/select")
    assert job["error"]["code"] == "conversation_not_found"


async def test_browser_closed_by_user(h):
    await h.open("Ada")
    await h.ok("POST", "/api/analysis/start")
    await asyncio.sleep(0.3)
    with suppress(Exception):  # the app may notice and clean up first
        await h.service.ig._ctx.close()
    job = await h.until("failed")
    assert job["error"]["code"] == "browser_closed"
    for _ in range(60):
        if "browser_disconnected" in await h.codes():
            break
        await asyncio.sleep(0.05)
    assert (await h.state())["account"] == "disconnected"
    assert (await h.done("POST", "/api/browser/connect"))["status"] == "finished"
