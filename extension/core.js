/* Decides whose a message is, matches what is on screen, and runs analysis and cleanup.
   The same rules as backend/app/{classifier,align,service}.py, acting on the page the user has open.
   Nothing here makes a network request or reads cookies. Message text stays in this tab's memory. */
(() => {
  // ---- whose message, what kind ---------------------------------------------------------
  const SENT = /^(you sent|you replied|gönderdin|sen gönderdin|yanıtladın|yanıt verdin)(?=\s|$|[:.,])/i;
  const FROM = /message from (\S+)$/i;

  function classifyOwner(raw, me) {
    let sent = raw.labels.some((l) => SENT.test(l)), foreign = raw.avatar;
    for (const l of raw.labels) {
      const m = FROM.exec(l);
      if (m && me) m[1].toLowerCase() === me.toLowerCase() ? (sent = true) : (foreign = true);
    }
    if (raw.side === "right" && raw.flexEnd && !foreign) return "outgoing";
    if (raw.side === "left" && !raw.flexEnd && !sent) return "incoming";
    return "ambiguous";
  }
  function classifyType(raw) {
    const has = (re, list) => list.some((x) => re.test(x));
    const texts = raw.texts.filter((t) => t.trim());
    if (has(/\/reels?\//i, raw.hrefs) || has(/^(clip|reel|reels|reels videosu)$/i, raw.labels)) return "reel";
    if (has(/\/(p|tv)\//i, raw.hrefs)) return "post";
    const playable = has(/^(play|oynat|pause|duraklat)(\s|$)/i, raw.labels);
    const duration = texts.length > 0 && texts.every((t) => /^\d{1,2}:\d{2}$/.test(t.trim()));
    if (raw.audio || (!raw.video && !raw.images && (has(/voice|audio|sesli|ses kayd/i, raw.labels) || (playable && duration)))) return "voice";
    if (raw.video || has(/^(video|open video|videoyu aç)/i, raw.labels) || (raw.images && playable)) return "video";
    if (raw.images) return texts.length ? "other" : "photo";
    if (texts.length) return "text";
    return raw.hrefs.length || raw.canvas ? "other" : "unknown";
  }
  function classify(raw, me) {
    const owner = classifyOwner(raw, me), type = classifyType(raw);
    const reason = owner === "incoming" ? "incoming" : owner === "ambiguous" ? "ambiguous_owner" : type === "unknown" ? "unknown_content" : null;
    const paths = [...new Set(raw.hrefs)].sort();
    return { uid: raw.uid, fp: JSON.stringify([owner, type, raw.texts, paths]), owner, type, eligible: !reason, reason };
  }

  // ---- matching the screen against the known sequence (oldest first) --------------------
  function blocks(a, b, out = new Map(), a0 = 0, a1 = a.length, b0 = 0, b1 = b.length) {
    let best = [0, 0, 0], prev = new Map();
    for (let i = a0; i < a1; i++) {
      const row = new Map();
      for (let j = b0; j < b1; j++) if (a[i] === b[j]) {
        const n = (prev.get(j - 1) || 0) + 1;
        row.set(j, n);
        if (n > best[2]) best = [i - n + 1, j - n + 1, n];
      }
      prev = row;
    }
    const [i, j, n] = best;
    if (n) {
      for (let k = 0; k < n; k++) out.set(i + k, j + k);
      blocks(a, b, out, a0, i, b0, j);
      blocks(a, b, out, i + n, a1, j + n, b1);
    }
    return out;
  }
  function newestFirst(a, b) {
    const out = new Map();
    for (const [i, j] of blocks([...a].reverse(), [...b].reverse())) out.set(a.length - 1 - i, b.length - 1 - j);
    return out;
  }
  function anchored(screen, known) {
    const where = new Map(known.filter((k) => k.uid >= 0).map((k) => [k.uid, k.fp]));
    const seen = screen.filter((s) => where.has(s.uid));
    return seen.length > 0 && seen.filter((s) => where.get(s.uid) === s.fp).length * 2 >= seen.length;
  }
  function align(screen, known, near = null) {
    const out = new Map();
    if (!screen.length || !known.length) return out;
    const anchors = [];
    if (anchored(screen, known)) {
      const where = new Map(known.map((k, j) => [k.uid, j]));
      screen.forEach((s, i) => {
        const j = s.uid >= 0 ? where.get(s.uid) : undefined;
        if (j !== undefined && known[j].fp === s.fp && (!anchors.length || j > anchors.at(-1)[1])) anchors.push([i, j]);
      });
    }
    const a = screen.map((s) => s.fp), b = known.map((k) => k.fp), n = a.length, slack = 2 * n + 60;
    anchors.forEach(([i, j]) => out.set(i, j));
    const fill = (i0, i1, j0, j1, how) => {
      j0 = Math.max(0, j0); j1 = Math.min(b.length, j1);
      if (i1 > i0 && j1 > j0) for (const [i, j] of how(a.slice(i0, i1), b.slice(j0, j1))) out.set(i0 + i, j0 + j);
    };
    if (!anchors.length) {
      const c = near === null ? b.length : near;
      fill(0, n, c - slack, c + slack, newestFirst);
      return out;
    }
    const first = anchors[0], last = anchors.at(-1);
    fill(0, first[0], first[1] - slack, first[1], newestFirst);
    for (let k = 1; k < anchors.length; k++) fill(anchors[k - 1][0] + 1, anchors[k][0], anchors[k - 1][1] + 1, anchors[k][1], blocks);
    fill(last[0] + 1, n, last[1] + 1, last[1] + slack, blocks);
    return out;
  }
  function longestRun(map) {
    let best = 0, run = 0, pi = -9, pj = -9;
    for (const [i, j] of [...map].sort((x, y) => x[0] - y[0])) {
      run = i === pi + 1 && j === pj + 1 ? run + 1 : 1;
      best = Math.max(best, run); pi = i; pj = j;
    }
    return best;
  }
  /* Offset o where a[i] is b[i + o], from content alone; null unless it is beyond doubt. */
  function overlap(a, b) {
    const found = [];
    for (let o = -a.length + 1; o < b.length; o++) {
      const i0 = Math.max(0, -o), i1 = Math.min(a.length, b.length - o), size = i1 - i0;
      if (size < Math.min(8, a.length, b.length) || (o >= 0 && size < a.length && b.length - o > a.length)) continue;
      let same = 0;
      for (let i = i0; i < i1; i++) same += a[i] === b[i + o];
      if (same >= 0.9 * size && (new Set(a.slice(i0, i1)).size >= 4 || (same === a.length && same === b.length))) found.push(o);
    }
    return found.length === 1 ? found[0] : null;
  }
  /* Adds the rows above the oldest known one. Returns how many, or null if something may be missing between. */
  function prependOlder(known, screen) {
    if (!screen.length) return 0;
    if (!known.length) { known.push(...screen); return screen.length; }
    let pairs;
    if (anchored(screen, known)) {
      const where = new Map(known.map((k, j) => [k.uid, j]));
      pairs = screen.map((s, i) => [i, where.get(s.uid)]).filter((p) => p[1] !== undefined);
      if (pairs.some((p, k) => k && p[1] <= pairs[k - 1][1])) return null;
    } else {
      const o = overlap(screen.map((s) => s.fp), known.slice(0, screen.length * 2 + 60).map((k) => k.fp));
      if (o === null) return null;
      pairs = screen.map((_, i) => [i, i + o]).filter((p) => p[1] >= 0 && p[1] < known.length);
    }
    for (const [i, j] of pairs) known[j] = screen[i];
    const older = screen.slice(0, Math.max(0, pairs[0][0] - pairs[0][1]));
    known.unshift(...older);
    return older.length;
  }
  /* Did before[index] really disappear? Its neighbours must remain and its place must be empty. */
  function removalVerdict(before, index, after) {
    const target = before[index], place = new Map(after.map((m, i) => [m.uid, i]));
    if (place.has(target.uid)) return "present";
    const prev = before.slice(Math.max(0, index - 3), index).reverse(), next = before.slice(index + 1, index + 4);
    if (!prev.length && !next.length) return after.some((m) => m.fp === target.fp) ? "present" : after.length ? "unknown" : "gone";
    const lo = prev.find((m) => place.has(m.uid)), hi = next.find((m) => place.has(m.uid));
    if ((prev.length && !lo) || (next.length && !hi)) return "unknown";
    const end = hi ? place.get(hi.uid) : after.length, start = lo ? place.get(lo.uid) + 1 : Math.max(0, end - 1);
    const known = new Set(before.map((m) => m.uid));
    return after.slice(start, end).some((m) => !known.has(m.uid) && m.fp === target.fp) ? "present" : "gone";
  }

  // ---- engine ---------------------------------------------------------------------------
  class Fault extends Error { constructor(code, params = {}) { super(code); this.code = code; this.params = params; } }
  class Stopped extends Error {}
  const TIMING = { poll: 120, settle: 600, scroll: 1200, load: 8000, ui: 5000, verify: 10000, top: 4 };
  const SKIPS = new Set(["no_unsend_option", "content_changed"]);
  const nap = (ms) => new Promise((r) => setTimeout(r, ms));
  const threadId = () => /\/direct\/t\/([^/?]+)/.exec(location.pathname)?.[1] || null;

  class Engine {
    constructor({ onChange, onLog, settings, timing }) {
      Object.assign(this, { onChange, onLog, settings, t: { ...TIMING, ...timing } });
      this.analysis = null; this.job = null; this.paused = this.stopping = false;
    }
    get dom() { return window.__idc; }
    get busy() { return !!this.job && !this.job.done; }

    // Control. While the tab is hidden the browser slows the page down, so work waits for it to be visible.
    pause() { if (this.busy) { this.paused = true; this.onChange(); } }
    resume() { this.paused = false; this.onChange(); }
    stop() { if (this.busy) { this.stopping = true; this.paused = false; this.onChange(); } }
    async checkpoint() {
      while (!this.stopping && (this.paused || document.hidden)) {
        this.job.hidden = document.hidden && !this.paused;
        this.onChange();
        await nap(250);
      }
      if (this.job.hidden) { this.job.hidden = false; this.onChange(); }
      if (this.stopping) throw new Stopped();
    }
    async sleep(ms) {
      for (const end = Date.now() + ms; Date.now() < end;) { await this.checkpoint(); await nap(Math.min(200, Math.max(1, end - Date.now()))); }
    }
    async until(test, ms) {
      for (const end = Date.now() + ms; ;) {
        const v = test();
        if (v || Date.now() >= end) return v;
        await nap(this.t.poll);
      }
    }
    async run(kind, work) {
      if (this.busy) throw new Fault("job_running");
      this.job = { kind, status: "running", total: 0, processed: 0, succeeded: 0, skipped: 0, failed: 0, found: 0, error: null, done: false };
      this.paused = this.stopping = false;
      this.onChange();
      const job = this.job;
      try {
        await work(job);
        job.status = "finished";
      } catch (e) {
        if (e instanceof Stopped) { job.status = "stopped"; this.onLog("job_stopped", "warning"); }
        else {
          job.status = "failed";
          job.error = e instanceof Fault ? { code: e.code, params: e.params } : { code: "internal_error", params: { detail: String(e?.message || e).slice(0, 120) } };
          this.onLog("job_failed", "error", { error: job.error.code, ...job.error.params });
        }
      }
      job.done = true; this.paused = this.stopping = false;
      this.onChange();
      return job;
    }

    // Reading
    guard(thread) {
      if (thread && threadId() !== thread) throw new Fault("thread_changed");
      const s = this.dom.pageState();
      if (s !== "logged_in" && s !== "loading") throw new Fault(s);
    }
    snapshot() {
      const s = this.dom.snapshot();
      if (!s.ok) { this.guard(); throw new Fault("interface_changed"); }
      return s;
    }
    async settled(waitBusy = true) {
      const end = Date.now() + this.t.load;
      for (let last = null; ;) {
        const s = this.snapshot();
        const sig = s.rows.map((r) => `${r.uid},${r.images},${r.texts.length},${Math.round(r.top)}`).join("|");
        if ((sig === last && !(waitBusy && s.busy)) || Date.now() >= end) return s;
        last = sig;
        await nap(this.t.settle / 2);
      }
    }
    async scroll(snap, older) {
      this.dom.scroller().scrollBy({ top: snap.view.height * (older ? -0.6 : 2), behavior: "instant" });
      await nap(this.t.scroll);
    }
    async toNewest(thread) {
      for (let i = 0; i < 2000; i++) {
        await this.checkpoint(); this.guard(thread);
        const s = await this.settled();
        if (s.atBottom) return s;
        this.dom.scroller().scrollBy({ top: s.view.height * 4, behavior: "instant" });
        await nap(this.t.poll);
      }
      throw new Fault("interface_changed");
    }
    read(snap) { return snap.rows.map((r) => classify(r, this.me)); }
    async open() {
      const thread = threadId();
      if (!thread) throw new Fault("no_chat_open");
      const info = await this.until(() => { const i = this.dom.threadInfo(); return i.ready && i.names.length ? i : null; }, this.t.load);
      this.guard(thread);
      if (!info) throw new Fault("interface_changed");
      const lang = this.dom.lang().slice(0, 2).toLowerCase();
      if (lang && lang !== "tr" && lang !== "en") throw new Fault("unsupported_language");
      this.me = this.dom.ownUsername();
      return { thread, name: info.names[0], username: info.username };
    }

    // Analysis: changes nothing
    analyse() {
      return this.run("analysis", async (job) => {
        this.analysis = null;
        const chat = await this.open(), known = [];
        this.onLog("analysis_started", "info", { name: chat.name });
        let reason = "error", oldest = null;
        try {
          let snap = await this.toNewest(chat.thread), idle = 0, stall = 0;
          for (; ;) {
            await this.checkpoint(); this.guard(chat.thread);
            let added = prependOlder(known, this.read(snap));
            for (let i = 0; added === null && i < 200 && !snap.atBottom; i++) { // jumped: go down until it overlaps again
              await this.checkpoint(); this.guard(chat.thread);
              await this.scroll(snap, false);
              snap = await this.settled();
              added = prependOlder(known, this.read(snap));
            }
            if (added === null) { reason = "gap"; break; }
            if (snap.labels.length) oldest = snap.labels[0];
            job.found = known.length; this.onChange();
            if (snap.atTop && !snap.busy) {
              idle = added ? 0 : idle + 1;
              if (snap.header && idle >= 1) { reason = null; break; }
              if (idle >= this.t.top) { reason = "top_unconfirmed"; break; }
            }
            stall = added ? 0 : stall + 1;
            if (stall > 60) { reason = "load_stalled"; break; }
            await this.scroll(snap, true);
            snap = await this.settled();
          }
        } catch (e) {
          if (!(e instanceof Stopped)) throw e;
          reason = "stopped";
          throw e;
        } finally {
          if (reason !== "error") {
            known.forEach((m) => { m.status = m.eligible ? "pending" : "skipped"; });
            this.analysis = { ...chat, known, gone: [], reason, oldest };
            this.onLog(reason ? "history_incomplete" : "history_complete", reason ? "warning" : "success", { count: known.length, ...(reason ? { reason } : {}) });
          }
        }
      });
    }
    targets(types) {
      if (!this.analysis) return [];
      const all = this.analysis.known.filter((m) => m.eligible && m.status !== "skipped" && m.status !== "unsent" && types.includes(m.type)).reverse();
      return this.settings().limit ? all.slice(0, this.settings().limit) : all;
    }

    // Cleanup: newest to oldest, one at a time. `count` is the number the user confirmed.
    cleanup(types, real, count) {
      return this.run(real ? "unsend" : "dry_run", async (job) => {
        const a = this.analysis, list = this.targets(types);
        if (!a) throw new Fault("no_analysis");
        if (!list.length) throw new Fault("nothing_eligible");
        if (real && count !== list.length) throw new Fault("confirmation_invalid");
        if ((await this.open()).thread !== a.thread) throw new Fault("thread_changed");
        const pending = new Set(list), known = a.known;
        known.forEach((k) => { k.uid = -1; }); // ids are re-learned from the screen
        job.total = list.length;
        this.onLog("cleanup_started", "info", { mode: job.kind, count: list.length, name: a.name });
        await this.toNewest(a.thread);
        let near = null, misses = 0, idle = 0, stall = 0, streak = 0, back = 0, lost = 0;
        while (pending.size) {
          await this.checkpoint(); this.guard(a.thread);
          const snap = await this.settled(false), screen = this.read(snap), map = align(screen, known, near);
          if (map.size && (anchored(screen, known) || longestRun(map) >= Math.min(6, screen.length, known.length))) {
            misses = 0;
            for (const [i, j] of map) known[j].uid = screen[i].uid;
            const at = [...map.values()];
            near = Math.min(...at);
            const last = Math.max(...at);
            const hit = [...map.keys()].sort((x, y) => y - x).find((i) => pending.has(known[map.get(i)]));
            if (hit !== undefined) {
              const target = known[map.get(hit)];
              const ok = await this.one(job, screen, hit, target, a.thread, real);
              pending.delete(target);
              job.processed++;
              if (ok === true && real) { known.splice(known.indexOf(target), 1); a.gone.push(target); }
              streak = ok === false ? streak + 1 : 0;
              this.onChange();
              if (streak >= 3) throw new Fault("too_many_failures", { count: streak });
              idle = stall = 0;
              if (pending.size) await this.sleep(real ? this.settings().delay * 1000 : Math.min(400, this.settings().delay * 1000));
              continue;
            }
            const waiting = known.map((k, j) => [k, j]).filter(([k]) => pending.has(k));
            if (waiting.some(([, j]) => j > last) && !snap.atBottom && back++ < 400) { await this.scroll(snap, false); continue; }
            for (const [k, j] of waiting) if (j > near) { pending.delete(k); lost++; }
            if (!pending.size) break;
          } else if (++misses > 12) throw new Fault("history_changed");
          if (snap.atTop && !snap.busy && ++idle >= this.t.top) break;
          stall = snap.atTop ? stall + 1 : 0;
          if (stall > this.t.top + 8) throw new Fault("list_stuck");
          await this.scroll(snap, true);
        }
        if (near === null && pending.size) throw new Fault("history_changed");
        lost += pending.size;
        if (lost) { job.skipped += lost; this.onLog("targets_not_found", "warning", { count: lost }); }
        this.onLog("cleanup_finished", "success", { mode: job.kind, succeeded: job.succeeded, skipped: job.skipped, failed: job.failed });
      });
    }
    async one(job, screen, index, target, thread, real) {
      const type = target.type;
      const same = (raw) => { const m = raw && classify(raw, this.me); return !!m && m.owner === "outgoing" && m.eligible && m.fp === target.fp; };
      let result = await this.act(screen[index].uid, thread, real, same);
      if (result === "done" && real) {
        try { result = await this.verify(screen, index, thread); }
        catch (e) {
          target.status = "failed"; target.reason = "unverified"; job.failed++;
          this.onLog("message_failed", "error", { type, reason: "unverified" });
          throw e;
        }
      }
      if (result === "done") {
        target.status = real ? "unsent" : "verified"; job.succeeded++;
        this.onLog(real ? "message_unsent" : "message_verified", "success", { type });
        return true;
      }
      const skip = SKIPS.has(result);
      target.status = skip ? "skipped" : "failed"; target.reason = result;
      job[skip ? "skipped" : "failed"]++;
      this.onLog(skip ? "message_skipped" : "message_failed", skip ? "warning" : "error", { type, reason: result });
      return skip ? null : false;
    }
    hover(row, over) {
      const b = row.getBoundingClientRect();
      const at = { bubbles: true, cancelable: true, view: window, clientX: b.x + b.width / 2, clientY: b.y + b.height / 2, pointerId: 1, pointerType: "mouse" };
      const names = over ? [["pointerover", 1], ["pointerenter", 0], ["pointermove", 1], ["mouseover", 1], ["mouseenter", 0], ["mousemove", 1]]
        : [["pointerout", 1], ["pointerleave", 0], ["mouseout", 1], ["mouseleave", 0]];
      for (const el of [row, ...row.querySelectorAll("div,span,a")].slice(0, 80))
        for (const [n, bubbles] of names) el.dispatchEvent(new (n[0] === "p" ? PointerEvent : MouseEvent)(n, { ...at, bubbles: !!bubbles }));
    }
    async escape(button) {
      for (let i = 0; i < 5; i++) {
        if (this.dom.menuState() === "none" && !this.dom.dialogCount()) return;
        if (i === 3 && button?.isConnected) button.click(); // the options button also toggles its menu
        else for (const el of new Set([document.activeElement || document.body, document.body]))
          el.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", code: "Escape", keyCode: 27, bubbles: true, cancelable: true }));
        await nap(this.t.poll * 2);
      }
      throw new Fault("unexpected_dialog");
    }
    /* Open one message's menu and, if `real`, choose Unsend there. Returns "done" or the reason it was left alone. */
    async act(uid, thread, real, same) {
      const d = this.dom;
      this.guard(thread);
      if (d.dialogCount()) throw new Fault("unexpected_dialog");
      const row = d.rowByUid(uid);
      if (!row) return "row_lost";
      row.scrollIntoView({ block: "center", behavior: "instant" });
      await nap(this.t.poll);
      if (!same(d.readRow(uid))) return d.readRow(uid) ? "content_changed" : "row_lost";
      const button = await this.until(() => { this.hover(row, true); return d.optionsButton(uid); }, this.t.ui / 2);
      if (!button) return "options_not_found";
      try {
        button.click();
        const menu = await this.until(() => { const m = d.menuState(); return m === "none" ? null : m; }, this.t.ui) || "none";
        if (menu !== "unsend") {
          await this.escape(button);
          if (menu === "many") throw new Fault("interface_changed");
          return menu === "other" ? "no_unsend_option" : "menu_not_opened";
        }
        if (!real) { await this.escape(button); return "done"; }
        try { await this.checkpoint(); } catch (e) { await this.escape(button); throw e; } // last chance for Pause or Stop
        this.guard(thread);
        const item = d.menuUnsend();
        if (!item || !same(d.readRow(uid))) { await this.escape(button); return "content_changed"; }
        item.click();
        const end = Date.now() + this.t.ui;
        let found = "none";
        while (Date.now() < end) {
          found = d.confirmState();
          if (found === "ready") { d.confirmButton().click(); return "done"; }
          if (found === "none" && !d.readRow(uid)) return "done";
          await nap(this.t.poll);
        }
        if (found === "unexpected") throw new Fault("unexpected_dialog"); // never guess: leave it for the user
        await this.escape(button);
        return "cancelled";
      } finally {
        if (row.isConnected) this.hover(row, false);
      }
    }
    async verify(before, index, thread) {
      const end = Date.now() + this.t.verify;
      for (let gone = 0; ;) {
        await nap(this.t.settle);
        const verdict = removalVerdict(before, index, this.read(this.snapshot()));
        gone = verdict === "gone" ? gone + 1 : 0;
        if (gone >= 2) return "done"; // twice in a row: Instagram puts the message back when its server refuses
        this.guard(thread);
        if (Date.now() >= end) return verdict === "present" ? "still_present" : "unverified";
      }
    }
  }

  window.__idcCore = { Engine, threadId, classify, classifyOwner, classifyType, align, prependOlder, removalVerdict };
})();
