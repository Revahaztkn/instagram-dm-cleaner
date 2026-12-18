"""Matching what is on screen against what is already known.

Instagram exposes no message id in its interface, and the same text ("ok") can
occur many times. So messages are identified by their place in the sequence:
each screenful overlaps the previous one, and the overlap tells us which rows
are new and which are duplicates. Sequences run oldest -> newest.
"""
from __future__ import annotations

from difflib import SequenceMatcher
from typing import Protocol, Sequence


class Item(Protocol):
    uid: int
    fingerprint: str


def _blocks(a: list[str], b: list[str], newest_first: bool) -> dict[int, int]:
    """Longest-common-block matching. newest_first resolves ties toward the end."""
    if newest_first:
        n, m = len(a), len(b)
        rev = _blocks(a[::-1], b[::-1], False)
        return {n - 1 - i: m - 1 - j for i, j in rev.items()}
    out: dict[int, int] = {}
    for i, j, size in SequenceMatcher(None, a, b, autojunk=False).get_matching_blocks():
        out.update({i + k: j + k for k in range(size)})
    return out


def align(screen: Sequence[Item], known: Sequence[Item], near: int | None = None) -> dict[int, int]:
    """Map screen index -> known index. `near` is the known index last worked on.

    DOM element ids (uid) anchor the mapping when an element survived since the
    last look; the rest is filled in by comparing fingerprints between anchors.
    """
    if not screen or not known:
        return {}
    by_uid = {k.uid: j for j, k in enumerate(known) if k.uid >= 0}
    seen = [(i, by_uid[s.uid]) for i, s in enumerate(screen) if s.uid in by_uid]
    good = [(i, j) for i, j in seen if known[j].fingerprint == screen[i].fingerprint]
    anchors: list[tuple[int, int]] = []
    if len(good) * 2 >= len(seen):  # otherwise elements are being recycled: ids mean nothing
        for i, j in good:
            if not anchors or j > anchors[-1][1]:
                anchors.append((i, j))

    a, b = [s.fingerprint for s in screen], [k.fingerprint for k in known]
    n, slack = len(a), 2 * len(a) + 60
    out = dict(anchors)

    def fill(i0: int, i1: int, j0: int, j1: int, newest_first: bool) -> None:
        j0, j1 = max(0, j0), min(len(b), j1)
        if i1 > i0 and j1 > j0:
            out.update({i0 + i: j0 + j for i, j in _blocks(a[i0:i1], b[j0:j1], newest_first).items()})

    if not anchors:
        centre = len(b) if near is None else near
        fill(0, n, centre - slack, centre + slack, True)
        return out
    first, last = anchors[0], anchors[-1]
    fill(0, first[0], first[1] - slack, first[1], True)
    for (i0, j0), (i1, j1) in zip(anchors, anchors[1:]):
        fill(i0 + 1, i1, j0 + 1, j1, False)
    fill(last[0] + 1, n, last[1] + 1, last[1] + slack, False)
    return out


def anchored(screen: Sequence[Item], known: Sequence[Item]) -> bool:
    """Do page elements seen before prove where this screen belongs?"""
    where = {k.uid: k.fingerprint for k in known if k.uid >= 0}
    seen = [where[s.uid] == s.fingerprint for s in screen if s.uid in where]
    return bool(seen) and sum(seen) * 2 >= len(seen)


def longest_run(mapping: dict[int, int]) -> int:
    best = run = 0
    last: tuple[int, int] | None = None
    for i, j in sorted(mapping.items()):
        run = run + 1 if last == (i - 1, j - 1) else 1
        best, last = max(best, run), (i, j)
    return best


def _overlap(a: list[str], b: list[str]) -> int | None:
    """Offset o where a[i] == b[i + o], from content alone. None unless it is beyond doubt.

    Chats repeat themselves, so a handful of equal messages proves nothing: the
    shared stretch must be long, varied, nearly identical and the only candidate.
    """
    found = []
    for o in range(-len(a) + 1, len(b)):
        i0, i1 = max(0, -o), min(len(a), len(b) - o)
        size = i1 - i0
        if size < min(8, len(a), len(b)) or (o >= 0 and size < len(a) and len(b) - o > len(a)):
            continue
        same = sum(a[i] == b[i + o] for i in range(i0, i1))
        if same >= 0.9 * size and (len(set(a[i0:i1])) >= 4 or same == len(a) == len(b)):
            found.append(o)
    return found[0] if len(found) == 1 else None


def prepend_older(known: list, screen: list) -> int | None:
    """Merge a screenful into `known`. Returns how many older rows were added, None on a gap.

    A gap means the screen shares too little with what we know to prove that
    nothing was missed in between.
    """
    if not screen:
        return 0
    if not known:
        known.extend(screen)
        return len(screen)
    if anchored(screen, known):
        # Same element, possibly newer content (an image finished loading).
        where = {k.uid: j for j, k in enumerate(known)}
        pairs = [(i, where[row.uid]) for i, row in enumerate(screen) if row.uid in where]
        if any(b[1] <= a[1] for a, b in zip(pairs, pairs[1:])):
            return None  # elements were shuffled: their ids prove nothing
    else:
        offset = _overlap([x.fingerprint for x in screen], [k.fingerprint for k in known[:len(screen) * 2 + 60]])
        if offset is None:
            return None
        pairs = [(i, i + offset) for i in range(len(screen)) if 0 <= i + offset < len(known)]
    for i, j in pairs:
        known[j] = screen[i]
    first, j = pairs[0]
    older = screen[:max(0, first - j)]
    known[:0] = older
    return len(older)


def removal_verdict(before: Sequence[Item], index: int, after: Sequence[Item]) -> str:
    """Did the row at before[index] really disappear? 'gone' | 'present' | 'unknown'.

    A row can leave the page because the list scrolled, so its neighbours must
    still be there for its absence to count. It can also come back as a new
    element when the server refuses, so its old place must be empty too.
    """
    target = before[index]
    place = {m.uid: i for i, m in enumerate(after)}
    if target.uid in place:
        return "present"
    prev = [m.uid for m in before[max(0, index - 3):index]]
    nxt = [m.uid for m in before[index + 1:index + 4]]
    if not prev and not nxt:
        if any(m.fingerprint == target.fingerprint for m in after):
            return "present"
        return "gone" if not after else "unknown"
    lo = next((place[u] for u in reversed(prev) if u in place), None)
    hi = next((place[u] for u in nxt if u in place), None)
    if (prev and lo is None) or (nxt and hi is None):
        return "unknown"
    start = lo + 1 if lo is not None else max(0, hi - 1)  # type: ignore[operator]
    known = {m.uid for m in before}
    redrawn = any(m.uid not in known and m.fingerprint == target.fingerprint for m in after[start:hi])
    return "present" if redrawn else "gone"
