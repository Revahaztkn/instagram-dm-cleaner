/* Read-only helpers evaluated in the page. They look at the rendered interface
   only: no cookies, storage, network calls or framework internals. */
(() => {
  if (window.__idc) return true;
  const ids = new WeakMap();
  let next = 1;
  const uid = (el) => { if (!ids.has(el)) ids.set(el, next++); return ids.get(el); };
  const clean = (s) => (s || "").replace(/[\u200b-\u200f\u202a-\u202e\u2066-\u2069]/g, "").replace(/\s+/g, " ").trim();
  const fold = (s) => clean(s).toLowerCase().replace(/i\u0307/g, "i").replace(/\u0131/g, "i");
  const box = (el) => el.getBoundingClientRect();
  const shown = (el) => { const r = box(el); return r.width > 0 && r.height > 0 && getComputedStyle(el).visibility !== "hidden"; };
  const MARK = "[role=none],[role=presentation]";
  const UNSEND = ["unsend", "unsend message", "göndermeyi geri al", "gönderimi geri al", "gönderiyi geri al",
    "gönderme işlemini geri al", "mesajı geri al", "geri al"].map(fold);
  const MENU_OTHER = ["reply", "forward", "copy", "report", "pin", "edit", "save", "download",
    "yanıtla", "ilet", "kopyala", "şikayet et", "bildir", "sabitle", "düzenle", "kaydet", "indir"].map(fold);
  const STATUS = /^(seen|görüldü|sent|gönderildi|delivered|teslim edildi|edited|düzenlendi|sending|gönderiliyor)\b.{0,30}$/i;
  const OPTIONS = /options for message|more options|message options|^more$|mesaj.*seçenek|diğer seçenek|daha fazla seçenek|^diğer$|^daha fazla$/i;
  const PROFILE_PATH = /^\/([A-Za-z0-9._]{1,30})\/$/;
  const NOT_PROFILE = new Set(["direct", "explore", "reels", "accounts", "stories", "p", "reel", "about", "legal"]);

  const pathOf = (a) => { try { return new URL(a.href, location.href).pathname; } catch { return ""; } };
  const profileOf = (a) => {
    const m = PROFILE_PATH.exec(pathOf(a).replace(/^\/mock(?=\/)/, ""));
    return m && !NOT_PROFILE.has(m[1]) ? m[1] : null;
  };
  function* leaves(root) {
    const w = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
    while (w.nextNode()) {
      const p = w.currentNode.parentElement;
      if (!p || p.closest("svg,style,script,[aria-haspopup=menu]")) continue;
      const t = clean(w.currentNode.data);
      if (t) yield [t, p];
    }
  }

  function list() {
    return document.querySelector("[data-pagelet='IGDMessagesList']") ||
      document.querySelector("[role=grid][aria-label]") ||
      document.querySelector("[aria-label^='Messages in conversation']");
  }
  function scroller(root) {
    const ok = (el) => /auto|scroll/.test(getComputedStyle(el).overflowY);
    const all = [...root.querySelectorAll("div")].filter(ok);
    const found = all.find((el) => el.scrollHeight > el.clientHeight + 1) || all[0];
    if (found) return found;
    for (let el = root; el && el !== document.body; el = el.parentElement) if (ok(el)) return el;
    return root;
  }
  /* The children of the element that holds the most full-width message rows. */
  function rowElements(sc) {
    const grid = [...sc.querySelectorAll("[role=row]")];
    if (grid.length) return grid;
    const width = sc.clientWidth;
    let best = null, score = 0;
    const visit = (el, depth) => {
      const kids = [...el.children].filter((c) => c.querySelector(MARK) && box(c).width >= width * 0.8);
      if (kids.length > score) { best = el; score = kids.length; }
      if (depth < 7) kids.forEach((c) => visit(c, depth + 1));
    };
    visit(sc, 0);
    return best ? [...best.children] : [];
  }
  /* Instagram pushes sent messages to the right with justify-content: flex-end.
     Newer Chromium versions report that computed value as "flow-end". */
  const END = new Set(["flex-end", "flow-end", "end", "right"]);
  function flexEnd(row) {
    const queue = [[row, 0]];
    while (queue.length) {
      const [el, d] = queue.shift();
      const s = getComputedStyle(el);
      if (s.display.includes("flex") && END.has(s.justifyContent)) return true;
      if (d < 8) for (const c of el.children) if (c.tagName !== "svg") queue.push([c, d + 1]);
    }
    return false;
  }
  const bigImage = (i) => { const r = box(i); return r.width >= 56 && r.height >= 56; };
  const labelOf = (e) => clean(e.tagName.toLowerCase() === "title" ? e.textContent : e.getAttribute("aria-label"));

  function read(row, view) {
    const r = box(row);
    const texts = [], rects = [];
    for (const [t, p] of leaves(row)) {
      const b = box(p);
      if (b.width <= 2 || !b.height) continue; // screen-reader-only text
      texts.push(t); rects.push(b);
    }
    const imgs = [...row.querySelectorAll("img")];
    const big = imgs.filter(bigImage);
    for (const m of [...big, ...row.querySelectorAll("video,audio,canvas")]) {
      const b = box(m);
      if (b.width && b.height) rects.push(b);
    }
    const real = texts.filter((t) => !STATUS.test(t));
    const labels = [...row.querySelectorAll("[aria-label],svg title")].map(labelOf).filter(Boolean);
    if (!rects.length) for (const e of row.querySelectorAll("svg,[role=button],[role=slider]")) {
      const b = box(e);
      if (b.width && b.height) rects.push(b);
    }
    let side = "none", cx = 0, cy = 0;
    if (rects.length) {
      const left = Math.min(...rects.map((b) => b.left)), right = Math.max(...rects.map((b) => b.right));
      const top = Math.min(...rects.map((b) => b.top)), bottom = Math.max(...rects.map((b) => b.bottom));
      const diff = (left - r.left) - (r.right - right);
      side = diff > 24 ? "right" : diff < -24 ? "left" : "center";
      cx = (left + right) / 2;
      cy = (Math.max(top, view.top) + Math.min(bottom, view.bottom)) / 2;
    }
    // A small picture at the far left is the other person's avatar.
    const avatar = imgs.some((i) => { const b = box(i); return b.width > 0 && b.width < 56 && b.left - r.left < 70; });
    return {
      uid: uid(row), side, flexEnd: flexEnd(row), avatar,
      texts: real.length ? real : texts, labels,
      hrefs: [...row.querySelectorAll("a[href]")].map(pathOf).filter((p) => p && p !== "/"),
      images: big.length, video: !!row.querySelector("video"), audio: !!row.querySelector("audio"),
      canvas: !!row.querySelector("canvas"),
      visible: r.bottom > view.top + 8 && r.top < view.bottom - 8, top: r.top, cx, cy,
    };
  }

  function snapshot() {
    const root = list();
    if (!root) return { ok: false };
    const sc = scroller(root), view = box(sc), h = view.height;
    const reverse = getComputedStyle(sc).flexDirection === "column-reverse" || sc.scrollTop < 0;
    const max = sc.scrollHeight - sc.clientHeight;
    const fromTop = reverse ? max + sc.scrollTop : sc.scrollTop;
    // Only a few screens around the viewport: long chats keep thousands of rows mounted.
    const near = rowElements(sc).filter((el) => {
      const b = box(el);
      return b.height > 0 && b.bottom > view.top - 3 * h && b.top < view.bottom + 3 * h;
    });
    const raw = near.map((el) => read(el, view)).sort((a, b) => a.top - b.top);
    const isMessage = (m) => m.side === "left" || m.side === "right" || m.flexEnd;
    const header = [...sc.querySelectorAll("a,[role=button],button")]
      .some((e) => /^(view profile|profili gör|profili görüntüle)$/i.test(clean(e.textContent)));
    return {
      ok: true, rows: raw.filter(isMessage),
      labels: raw.filter((m) => !isMessage(m)).flatMap((m) => m.texts).filter((t) => /\d{1,2}[:.]\d{2}/.test(t) && t.length < 40),
      atTop: fromTop <= 3, atBottom: max - fromTop <= 3, header,
      busy: [...sc.querySelectorAll("[role=progressbar]")].some((e) => {
        const b = box(e);
        return b.height > 0 && b.bottom > view.top - 100 && b.top < view.bottom + 100;
      }),
      view: { x: view.left + view.width / 2, y: view.top + h / 2, height: h },
    };
  }
  function rowByUid(id) {
    const root = list();
    return root ? rowElements(scroller(root)).find((el) => ids.get(el) === id) || null : null;
  }
  const readRow = (id) => {
    const el = rowByUid(id);
    return el ? read(el, box(scroller(list()))) : null;
  };
  /* The options button that appears when a row is hovered. Null unless exactly one matches. */
  function optionsButton(id) {
    const row = rowByUid(id);
    if (!row) return null;
    const hits = new Set();
    for (const e of row.querySelectorAll("[aria-label],svg title")) {
      const b = OPTIONS.test(labelOf(e)) && e.closest("[role=button],button");
      if (b && row.contains(b) && shown(b)) hits.add(b);
    }
    if (!hits.size) row.querySelectorAll("[aria-haspopup=menu]").forEach((b) => shown(b) && hits.add(b));
    return hits.size === 1 ? [...hits][0] : null;
  }
  const LAYER = "[role=menu],[role=dialog],[role=alertdialog]";
  const outside = (el) => { const l = list(); return !l || !l.contains(el) || !!el.closest(LAYER); };
  function exact(scope, words) {
    const out = [];
    for (const [t, p] of leaves(scope)) if (words.includes(fold(t)) && shown(p) && outside(p)) out.push(p);
    return out;
  }
  const dialogs = () => [...document.querySelectorAll("[role=dialog],[role=alertdialog]")].filter(shown);
  const clickable = (e) => e.closest("[role=menuitem],[role=button],button");
  const menuItems = () => exact(document.body, UNSEND).filter(clickable);
  function menuState() {
    const n = menuItems().length;
    if (n) return n === 1 ? "unsend" : "many";
    return exact(document.body, MENU_OTHER).some((e) => e.closest("[role=menu],[role=menuitem],[role=dialog],[role=listbox]")) ? "other" : "none";
  }
  const menuUnsend = () => { const u = menuItems(); return u.length === 1 ? clickable(u[0]) : null; };
  function confirmButton() {
    for (const d of dialogs()) {
      if (d.querySelector("[role=menuitem]")) continue;
      const b = exact(d, UNSEND).map((e) => e.closest("button,[role=button]")).filter(Boolean);
      if (b.length) return b[b.length - 1]; // a heading with the same word is not a button
    }
    return null;
  }
  function confirmState() {
    if (!dialogs().some((d) => !d.querySelector("[role=menuitem]"))) return "none";
    return confirmButton() ? "ready" : "unexpected";
  }

  /* Account / blocking state. Text in the message and chat lists is ignored, so a
     message that says "try again later" is never mistaken for a warning. */
  function pageState() {
    const path = location.pathname;
    if (/\/(challenge|checkpoint|suspended)\b|\/auth_platform\//.test(path)) return "challenge_required";
    if (document.querySelector("iframe[src*=captcha],iframe[title*=captcha i],#recaptcha,[id^=captcha]")) return "captcha_required";
    if (/\/accounts\/(login|emailsignup)/.test(path) ||
      document.querySelector("input[name=username],input[type=password]")) return "login_required";
    const skip = [list(), chatScroller()].filter(Boolean);
    let text = "";
    for (const [t, p] of leaves(document.body)) if (!skip.some((s) => s.contains(p))) text += t + "\n";
    if (/try again later|action blocked|we restrict certain activity|temporarily blocked|daha sonra tekrar dene|işlem engellendi|geçici olarak engellendi|belirli hareketleri sınırla/i.test(text)) return "rate_limited";
    if (/confirm it's you|confirm you're human|suspicious login|sen olduğunu doğrula|insan olduğunu onayla/i.test(text)) return "challenge_required";
    if (list() || chatRows().length || document.querySelector("a[href*='/direct/inbox']")) return "logged_in";
    return "loading";
  }
  function ownUsername() {
    for (const a of document.querySelectorAll("a[href]")) {
      if (a.closest("[data-pagelet^='IGD'],main")) continue;
      const u = profileOf(a);
      if (u && a.querySelector("img")) return u;
    }
    return null;
  }

  /* Chat list: rows with an avatar and text that share one column. */
  function chatRows() {
    const msg = list();
    const links = [...document.querySelectorAll("a[href*='/direct/t/']")].filter((a) => shown(a) && !(msg && msg.contains(a)));
    const pool = links.length ? links : [...document.querySelectorAll("[role=button],[role=listitem],[role=row]")];
    const rows = pool.filter((e) => {
      if (msg && msg.contains(e)) return false;
      const r = box(e);
      return r.width > 150 && r.height >= 44 && r.height <= 120 && e.querySelector("img") && clean(e.textContent);
    });
    const outer = rows.filter((e) => !rows.some((o) => o !== e && o.contains(e)));
    const columns = new Map();
    for (const e of outer) {
      const k = Math.round(box(e).left / 8);
      columns.set(k, [...(columns.get(k) || []), e]);
    }
    return [...columns.values()].sort((a, b) => b.length - a.length)[0] || [];
  }
  function chatScroller() {
    const rows = chatRows();
    for (let el = rows[0] && rows[0].parentElement; el && el !== document.body; el = el.parentElement)
      if (/auto|scroll/.test(getComputedStyle(el).overflowY)) return el;
    return null;
  }
  const chatName = (e) => { for (const [t, p] of leaves(e)) if (shown(p)) return t; return ""; };
  function chats() {
    const sc = chatScroller(), v = sc && box(sc);
    return {
      rows: chatRows().map((e) => {
        const a = e.matches("a[href*='/direct/t/']") ? e : e.querySelector("a[href*='/direct/t/']");
        const m = a && /\/direct\/t\/([^/?]+)/.exec(a.href);
        return { uid: uid(e), name: chatName(e), thread_id: m ? m[1] : null };
      }).filter((r) => r.name),
      atBottom: !sc || sc.scrollHeight - sc.clientHeight - sc.scrollTop <= 3,
      busy: !!sc && [...sc.querySelectorAll("[role=progressbar]")].some(shown),
      view: v ? { x: v.left + v.width / 2, y: v.top + v.height / 2, height: v.height } : null,
    };
  }
  const chatByUid = (id) => chatRows().find((e) => ids.get(e) === id) || null;

  /* Names and profile link shown above the open conversation. */
  function threadInfo() {
    const m = /\/direct\/t\/([^/?]+)/.exec(location.pathname);
    const thread_id = m ? m[1] : null, root = list();
    if (!root) return { thread_id, ready: false, names: [], username: null };
    const r = box(root), sc = chatScroller(), names = [];
    let username = null;
    const above = (b) => b.width > 0 && b.bottom <= r.top + 8 && b.top >= r.top - 160 && b.left >= r.left - 8 && b.right <= r.right + 8;
    for (const [t, p] of leaves(document.body))
      if (!root.contains(p) && !(sc && sc.contains(p)) && above(box(p))) names.push(t);
    for (const a of document.querySelectorAll("a[href]"))
      if (!root.contains(a) && above(box(a)) && profileOf(a)) { username = profileOf(a); break; }
    return { thread_id, ready: true, names, username };
  }
  const notNow = () => {
    const d = dialogs()[0], words = ["not now", "şimdi değil"].map(fold);
    return d ? [...d.querySelectorAll("button,[role=button]")].find((b) => words.includes(fold(b.textContent))) || null : null;
  };

  window.__idc = { snapshot, readRow, rowByUid, optionsButton, menuState, menuUnsend, confirmState, confirmButton,
    pageState, ownUsername, chats, chatByUid, threadInfo, notNow, dialogCount: () => dialogs().length,
    lang: () => document.documentElement.lang || "",
    scroller: () => scroller(list()) };
  return true;
})()
