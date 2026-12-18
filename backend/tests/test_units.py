import random
import sqlite3

import pytest

from app.align import align, prepend_older, removal_verdict
from app.classifier import Message, classify, classify_owner, classify_type
from app.config import Config
from app.db import Database
from app.instagram import same_name

SALT = "ab" * 32


def raw(**kw):
    return {"uid": 1, "side": "right", "flexEnd": True, "avatar": False, "texts": [], "labels": [], "hrefs": [],
            "images": 0, "video": False, "audio": False, "canvas": False, "visible": True, **kw}


@pytest.mark.parametrize("kw, want", [
    ({}, "outgoing"),
    ({"side": "left", "flexEnd": False, "avatar": True}, "incoming"),
    ({"side": "left", "flexEnd": False}, "incoming"),
    ({"side": "right", "flexEnd": False}, "ambiguous"),
    ({"side": "left", "flexEnd": True}, "ambiguous"),
    ({"side": "center", "flexEnd": True}, "ambiguous"),
    ({"avatar": True}, "ambiguous"),
    ({"labels": ["See more options for message from someone"]}, "ambiguous"),
    ({"labels": ["See more options for message from Me"]}, "outgoing"),
    ({"side": "left", "flexEnd": False, "labels": ["You sent"]}, "ambiguous"),
])
def test_owner_needs_agreeing_signals(kw, want):
    assert classify_owner(raw(**kw), "me") == want


@pytest.mark.parametrize("kw, want", [
    ({"texts": ["selam"]}, "text"),
    ({"texts": ["12:30"]}, "text"),
    ({"images": 1, "labels": ["Open photo"]}, "photo"),
    ({"video": True}, "video"),
    ({"images": 1, "labels": ["Play"]}, "video"),
    ({"hrefs": ["/reel/abc/"], "images": 1, "texts": ["x"]}, "reel"),
    ({"hrefs": ["/p/abc/"], "images": 1}, "post"),
    ({"texts": ["0:12"], "labels": ["Oynat"]}, "voice"),
    ({"audio": True}, "voice"),
    ({"images": 1, "texts": ["Hikâye"]}, "other"),
    ({}, "unknown"),
])
def test_type(kw, want):
    assert classify_type(raw(**kw)) == want


def test_unknown_content_and_incoming_are_never_eligible():
    assert not classify(raw(), SALT).eligible
    assert not classify(raw(texts=["a"], side="left", flexEnd=False), SALT).eligible
    assert classify(raw(texts=["a"]), SALT).eligible


def test_fingerprint_hides_text_and_depends_on_owner_and_salt():
    a = classify(raw(texts=["gizli"]), SALT).fingerprint
    assert "gizli" not in a
    assert a == classify(raw(texts=["gizli"], uid=9), SALT).fingerprint
    assert a != classify(raw(texts=["gizli"]), "cd" * 32).fingerprint
    assert a != classify(raw(texts=["gizli"], side="left", flexEnd=False), SALT).fingerprint


def msg(uid, fp):
    return Message(uid, fp, "outgoing", "text", True, None)


@pytest.mark.parametrize("seed", range(30))
@pytest.mark.parametrize("remount", [False, True])
def test_scan_counts_repeated_messages_exactly_once(seed, remount):
    rng = random.Random(seed)
    truth = [rng.choice("aabbcdefghijk") for _ in range(80)]
    known, start, look = [], 68, 0
    while start > 0:
        start = max(0, start - rng.randint(1, 8))
        base = look * 1000 if remount else 0  # remount: every element is new each time
        screen = [msg(base + i, truth[i]) for i in range(start, min(80, start + 20))]
        assert prepend_older(known, screen) is not None
        look += 1
    assert [k.fingerprint for k in known] == truth


@pytest.mark.parametrize("seed", range(1500))
def test_scan_is_either_right_or_admits_a_gap(seed):
    """Jumps of any size, remounted rows, very repetitive text: never a silently wrong merge."""
    rng = random.Random(seed)
    truth = [rng.choice("aaaabbc" if seed % 2 else "aabcdefgh") for _ in range(120)]
    known, end = [msg(i, truth[i]) for i in range(100, 120)], 120
    for look in range(1, 12):
        start = rng.randint(0, 100)
        before = len(known)
        added = prepend_older(known, [msg(look * 1000 + i, truth[i]) for i in range(start, start + 20)])
        assert len(known) == before + (added or 0)
        assert [k.fingerprint for k in known] == truth[end - len(known):]


def test_scan_of_identical_messages_uses_element_ids():
    known = []
    for start in (30, 20, 10, 0):
        assert prepend_older(known, [msg(i, "ok") for i in range(start, start + 20)]) is not None
    assert len(known) == 50


def test_scan_survives_content_that_changes_after_loading():
    known = [msg(i, c) for i, c in enumerate("abcdef", 10)]
    screen = [msg(8, "x"), msg(9, "y"), msg(10, "A!"), *[msg(i, c) for i, c in enumerate("bcdef", 11)]]
    assert prepend_older(known, screen) == 2
    assert [k.fingerprint for k in known] == ["x", "y", "A!", "b", "c", "d", "e", "f"]


def test_gap_is_reported_not_hidden():
    known = [msg(i, f"k{i}") for i in range(10)]
    assert prepend_older(known, [msg(100 + i, f"other{i}") for i in range(10)]) is None
    assert len(known) == 10


def test_repeated_small_talk_is_not_mistaken_for_an_overlap():
    """Regression: a jump over 11 messages was merged because a few 'ok's matched."""
    from app.mock_instagram import conversation
    texts = [f"{m['mine']}{m['type']}{m['text']}" for m in conversation(64)]
    known = [msg(i, t) for i, t in enumerate(texts[44:])]
    assert prepend_older(known, [msg(100 + i, t) for i, t in enumerate(texts[:43])]) is None
    assert len(known) == 20


def test_align_tolerates_new_and_removed_messages():
    known = [msg(-1, c) for c in "abcdefghij"]
    screen = [msg(i, c) for i, c in enumerate(["d", "e", "g", "h", "i", "j", "NEW"])]
    assert align(screen, known) == {0: 3, 1: 4, 2: 6, 3: 7, 4: 8, 5: 9}


def test_removal_verdict():
    before = [msg(i, "ok") for i in range(5)]
    assert removal_verdict(before, 2, before) == "present"
    assert removal_verdict(before, 2, [m for m in before if m.uid != 2]) == "gone"
    assert removal_verdict(before, 2, []) == "unknown"  # scrolled away is not proof
    assert removal_verdict(before, 2, before[:2]) == "unknown"
    assert removal_verdict(before[:1], 0, []) == "gone"
    assert removal_verdict(before, 2, [*before[:2], msg(99, "ok"), *before[3:]]) == "present"  # redrawn after a refusal
    assert removal_verdict(before, 4, [*before[:4], msg(99, "ok")]) == "present"
    assert removal_verdict(before, 0, [msg(98, "older"), *before[1:]]) == "gone"


def test_same_name():
    assert same_name("Ada", ["ada", "ada_l"])
    assert same_name("Çok uzun bir gru…", ["Çok uzun bir grup adı"])
    assert not same_name("Ada", ["Adam"])
    assert not same_name("A…", ["Ahmet"])


def test_database_persists_recovers_and_marks_interrupted(tmp_path):
    path = tmp_path / "x.db"
    db = Database(path)
    salt = db.get_setting("fingerprint_salt")
    db.upsert_conversations([{"key": "k", "name": "Ada", "ordinal": 0, "thread_id": None, "position": 0}])
    db.create_session(1, "analysis")
    db.close()
    db = Database(path)
    assert db.get_setting("fingerprint_salt") == salt
    assert db.interrupted == 1
    assert db.one("SELECT status FROM sessions")["status"] == "interrupted"
    db.close()

    path.write_bytes(b"this is not a database" * 100)
    for s in ("-wal", "-shm"):
        (tmp_path / f"x.db{s}").unlink(missing_ok=True)
    db = Database(path)
    assert db.recovered_from and (tmp_path / db.recovered_from).exists()
    assert db.all("SELECT * FROM conversations") == []
    db.close()


def test_database_failure_is_an_app_error(tmp_path):
    from app.errors import AppError
    db = Database(tmp_path / "x.db")
    with pytest.raises(AppError) as e:
        db.run("INSERT INTO missing VALUES (1)")
    assert e.value.code == "database_error"
    db.close()


def test_schema_has_no_place_for_message_bodies(tmp_path):
    db = Database(tmp_path / "x.db")
    cols = {r[1] for r in sqlite3.connect(tmp_path / "x.db").execute("PRAGMA table_info(messages)")}
    assert cols == {"id", "session_id", "position", "fingerprint", "owner", "type", "eligible", "status", "reason"}
    db.close()


def test_base_url_cannot_point_elsewhere():
    with pytest.raises(ValueError):
        Config(base_url="https://example.com")
