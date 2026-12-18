"""The unsend engine against the mock page. Nothing here can reach a real account."""
import asyncio

from app.mock_instagram import conversation


def mine(mock, thread="71"):
    return [m["id"] for m in mock.messages(thread) if m["mine"]]


async def test_dry_run_deletes_nothing_and_checks_the_menu(h, mock):
    ids = mine(mock, "72")
    mock.no_unsend = {ids[0]}
    await h.open("Çağrı Işık")
    await h.analyse()
    await h.start_cleanup(dry_run=True)
    job = await h.until("finished", "failed")
    assert job["status"] == "finished", job
    assert job["counts"] == {"succeeded": len(ids) - 1, "skipped": 1, "failed": 0}
    assert mock.unsent == []
    assert (await h.state())["analysis"]["eligible"] == len(ids) - 1


async def test_unsend_removes_only_own_messages(h, mock):
    ids, theirs = mine(mock), [m["id"] for m in mock.messages("71") if not m["mine"]]
    others = {k: len(v["messages"]) for k, v in mock.threads.items() if k != "71"}
    await h.open("Ada")
    await h.analyse()
    await h.start_cleanup()
    job = await h.until("finished", "failed")
    assert job["status"] == "finished", job
    assert job["counts"] == {"succeeded": len(ids), "skipped": 0, "failed": 0}
    assert sorted(mock.unsent) == ids
    assert [m["id"] for m in mock.messages("71")] == theirs
    assert others == {k: len(v["messages"]) for k, v in mock.threads.items() if k != "71"}
    a = (await h.state())["analysis"]
    assert a["unsent"] == len(ids) and a["eligible"] == 0


async def test_unsend_with_unmounting_rows_and_english_ui(h, mock):
    mock.virtual, mock.lang = True, "en"
    ids = mine(mock)
    await h.open("Ada")
    await h.analyse()
    await h.start_cleanup()
    job = await h.until("finished", "failed")
    assert job["status"] == "finished" and sorted(mock.unsent) == ids, job


async def test_list_that_becomes_too_short_to_scroll_is_reopened(h, mock):
    mock.scroll_only = True
    ids = mine(mock)
    await h.open("Ada")
    await h.analyse()
    await h.start_cleanup()
    job = await h.until("finished", "failed")
    assert job["status"] == "finished" and sorted(mock.unsent) == ids, job


async def test_jump_does_not_leave_messages_behind(h, mock):
    h.service.cfg.timing.scroll_wait = 0.8
    mock.threads["71"]["messages"] = conversation(64, 100)
    photos = [m["id"] for m in mock.messages("71") if m["mine"] and m["type"] != "text"]
    await h.open("Ada")
    await h.analyse()
    await h.start_cleanup(types=["photo", "video", "post", "reel", "voice", "other"])
    job = await h.until("finished", "failed")
    assert job["status"] == "finished" and sorted(mock.unsent) == photos, job


async def test_type_filter_and_messages_sent_after_the_analysis(h, mock):
    photos = [m["id"] for m in mock.messages("71") if m["mine"] and m["type"] == "photo"]
    assert photos
    await h.open("Ada")
    await h.analyse()
    mock.messages("71").append({"id": 900, "mine": True, "type": "photo", "text": "", "stamp": False})
    mock.messages("71").append({"id": 901, "mine": True, "type": "text", "text": "yeni mesaj", "stamp": False})
    await h.start_cleanup(types=["photo"])
    job = await h.until("finished", "failed")
    assert job["status"] == "finished", job
    assert len(mock.unsent) == len(photos)
    assert 901 not in mock.unsent


async def test_confirmation_is_mandatory_single_use_and_exact(h, mock):
    await h.open("Çağrı Işık")
    await h.analyse()
    t = await h.ok("POST", "/api/cleanup/prepare", types=["text"])
    for body in ({"token": t["token"], "dry_run": False}, {"token": "x", "dry_run": False, "confirm_count": t["count"]},
                 {"token": t["token"], "dry_run": False, "confirm_count": t["count"] + 1}):
        r = await h.http.post("/api/cleanup/start", json=body)
        assert r.json()["error"]["code"] == "confirmation_invalid"
    await h.done("POST", "/api/cleanup/start", token=t["token"])  # dry run is the default
    assert mock.unsent == []
    r = await h.http.post("/api/cleanup/start", json={"token": t["token"]})
    assert r.json()["error"]["code"] == "confirmation_invalid"


async def test_pause_resume_stop_then_continue(h, mock):
    ids = mine(mock)
    h.service.db.set_settings({"action_delay": 0.3})
    await h.open("Ada")
    await h.analyse()
    await h.start_cleanup()
    while len(mock.unsent) < 2:
        await asyncio.sleep(0.03)
    r = await h.http.post("/api/analysis/start")
    assert r.json()["error"]["code"] == "job_running"
    await h.ok("POST", "/api/job/pause")
    await asyncio.sleep(1.2)  # the message in flight may finish; after that nothing moves
    held = len(mock.unsent)
    await asyncio.sleep(1)
    assert len(mock.unsent) == held and (await h.state())["job"]["status"] == "paused"
    await h.ok("POST", "/api/job/resume")
    while len(mock.unsent) <= held:
        await asyncio.sleep(0.03)
    await h.ok("POST", "/api/job/stop")
    job = await h.until("stopped")
    count = len(mock.unsent)
    assert job["counts"]["succeeded"] == count < len(ids)
    await asyncio.sleep(0.6)
    assert len(mock.unsent) == count

    h.service.db.set_settings({"action_delay": 0})  # the same analysis can be continued
    await h.start_cleanup()
    assert (await h.until("finished", "failed"))["status"] == "finished"
    assert sorted(mock.unsent) == ids


async def test_refused_unsend_is_a_failure_not_a_success(h, mock):
    ids = mine(mock, "72")
    mock.refuse = {ids[-1]}
    await h.open("Çağrı Işık")
    await h.analyse()
    await h.start_cleanup()
    job = await h.until("finished", "failed")
    assert job["counts"] == {"succeeded": len(ids) - 1, "skipped": 0, "failed": 1}
    assert ids[-1] not in mock.unsent


async def test_repeated_failures_stop_the_run(h, mock):
    mock.refuse = set(mine(mock))
    await h.open("Ada")
    await h.analyse()
    await h.start_cleanup()
    job = await h.until("finished", "failed")
    assert job["error"]["code"] == "too_many_failures" and job["counts"]["failed"] == 3


async def test_rate_limit_stops_immediately(h, mock):
    mock.rate_limit_after = 2
    await h.open("Ada")
    await h.analyse()
    await h.start_cleanup()
    job = await h.until("finished", "failed")
    assert job["error"]["code"] == "rate_limited"
    assert len(mock.unsent) == 2 and job["counts"]["succeeded"] == 2


async def test_unexpected_dialog_stops(h, mock):
    mock.strange_dialog = True
    await h.open("Ada")
    await h.analyse()
    await h.start_cleanup()
    job = await h.until("finished", "failed")
    assert job["error"]["code"] == "unexpected_dialog" and mock.unsent == []


async def test_run_limit(h, mock):
    h.service.db.set_settings({"max_per_run": 3})
    await h.open("Ada")
    await h.analyse()
    assert (await h.start_cleanup())["count"] == 3
    await h.until("finished")
    assert len(mock.unsent) == 3
    assert "limit_reached" in await h.codes()


async def test_replaced_history_is_refused(h, mock):
    await h.open("Ada")
    await h.analyse()
    mock.threads["71"]["messages"] = [{"id": 8000 + i, "mine": True, "type": "text", "text": f"başka {i}", "stamp": False}
                                      for i in range(30)]
    await h.start_cleanup()
    job = await h.until("finished", "failed")
    assert job["error"]["code"] == "history_changed" and mock.unsent == []


async def test_history_list_and_clear(h, mock):
    await h.open("Çağrı Işık")
    await h.analyse()
    await h.start_cleanup(dry_run=True)
    await h.until("finished")
    assert [s["kind"] for s in await h.ok("GET", "/api/sessions")] == ["dry_run", "analysis"]
    sid = (await h.state())["analysis"]["session"]["id"]
    assert len(await h.ok("GET", f"/api/analysis/{sid}/strip")) == 6
    page = await h.ok("GET", f"/api/analysis/{sid}/messages?owner=outgoing&size=2")
    assert page["total"] == len(mine(mock, "72")) and len(page["items"]) == 2
    await h.ok("POST", "/api/history/clear")
    assert await h.ok("GET", "/api/sessions") == []
