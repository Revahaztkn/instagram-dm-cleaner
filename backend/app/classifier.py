"""Pure decisions about a message row: whose it is, what it is, may we touch it.

Input is the plain dict that dom.js extracts for one row. No browser needed,
so every rule here is unit tested.
"""
from __future__ import annotations

import hashlib
import hmac
import re
from dataclasses import dataclass
from typing import Any

TYPES = ("text", "photo", "video", "post", "reel", "voice", "other", "unknown")

_SENT = re.compile(r"^(you sent|you replied|gönderdin|sen gönderdin|yanıtladın|yanıt verdin)\b", re.I)
_DURATION = re.compile(r"^\d{1,2}:\d{2}$")
_REEL = re.compile(r"/reels?/", re.I)
_POST = re.compile(r"/(p|tv)/", re.I)
_VOICE = re.compile(r"voice|audio|sesli|ses kayd", re.I)
_PLAY = re.compile(r"^(play|oynat|pause|duraklat)\b", re.I)
_REEL_LABEL = re.compile(r"^(clip|reel|reels|reels videosu)$", re.I)
_VIDEO_LABEL = re.compile(r"^(video|open video|videoyu aç)", re.I)
_OPTIONS_FROM = re.compile(r"message from (\S+)$", re.I)


@dataclass
class Message:
    uid: int
    fingerprint: str
    owner: str
    type: str
    eligible: bool
    reason: str | None
    visible: bool = True


def classify_owner(raw: dict[str, Any], own_username: str | None = None) -> str:
    """Outgoing requires two independent layout signals to agree and none to object.

    1. the row's flex alignment (Instagram pushes sent bubbles to flex-end)
    2. where the bubble is actually painted
    A sender link/avatar, or an options label naming someone else, vetoes it.
    The live "Unsend" menu item is a further check at action time.
    """
    side, end = raw.get("side"), bool(raw.get("flexEnd"))
    foreign = bool(raw.get("avatar"))
    sent_label = any(_SENT.match(s) for s in raw.get("labels", []))
    for label in raw.get("labels", []):
        m = _OPTIONS_FROM.search(label)
        if m and own_username:
            if m.group(1).lower() == own_username.lower():
                sent_label = True
            else:
                foreign = True
    if side == "right" and end and not foreign:
        return "outgoing"
    if side == "left" and not end and not sent_label:
        return "incoming"
    return "ambiguous"


def classify_type(raw: dict[str, Any]) -> str:
    hrefs, labels = raw.get("hrefs", []), raw.get("labels", [])
    texts = [t for t in raw.get("texts", []) if t.strip()]
    if any(_REEL.search(h) for h in hrefs) or any(_REEL_LABEL.match(x) for x in labels):
        return "reel"
    if any(_POST.search(h) for h in hrefs):
        return "post"
    duration_only = bool(texts) and all(_DURATION.match(t.strip()) for t in texts)
    playable = any(_PLAY.match(x) for x in labels)
    if raw.get("audio") or (not raw.get("video") and not raw.get("images") and
                            (any(_VOICE.search(x) for x in labels) or (playable and duration_only))):
        return "voice"
    if raw.get("video") or any(_VIDEO_LABEL.match(x) for x in labels) or (raw.get("images") and playable):
        return "video"
    if raw.get("images"):
        # Picture plus a caption/title is a shared card (story, profile, link preview).
        return "other" if texts else "photo"
    if texts:
        return "text"
    return "other" if hrefs or raw.get("canvas") else "unknown"


def fingerprint(raw: dict[str, Any], owner: str, kind: str, salt: str) -> str:
    """Keyed one-way hash, so identical messages compare equal but bodies are not recoverable."""
    paths = sorted({h.split("?")[0] for h in raw.get("hrefs", [])})
    body = "\x1f".join([owner, kind, "\x1e".join(raw.get("texts", [])), "\x1e".join(paths)])
    return hmac.new(bytes.fromhex(salt), body.encode(), hashlib.sha256).hexdigest()[:32]


def classify(raw: dict[str, Any], salt: str, own_username: str | None = None) -> Message:
    owner, kind = classify_owner(raw, own_username), classify_type(raw)
    reason = None
    if owner == "incoming":
        reason = "incoming"
    elif owner == "ambiguous":
        reason = "ambiguous_owner"
    elif kind == "unknown":
        reason = "unknown_content"
    return Message(raw["uid"], fingerprint(raw, owner, kind, salt), owner, kind, reason is None, reason,
                   bool(raw.get("visible", True)))
