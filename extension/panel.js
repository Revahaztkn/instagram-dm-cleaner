/* The panel shown on Instagram's message pages. It lives in a closed-off shadow root,
   so Instagram's styles do not reach it and it does not disturb the page. */
(() => {
  if (document.getElementById("idc-panel")) return;
  const { Engine, threadId } = window.__idcCore;
  const TEXT = window.__idcText, TYPES = ["text", "photo", "video", "post", "reel", "voice", "other"];
  const settings = { lang: "tr", delay: 4, limit: 3 };
  const ui = { open: true, types: [...TYPES], real: false, asking: 0, logs: [], notice: null };
  const t = (key, p = {}) => {
    const [g, k] = key.split("."), s = TEXT[settings.lang][g]?.[k] ?? key;
    return s.replace(/\{(\w+)\}/g, (_, n) => (typeof p[n] === "number" ? num(p[n]) : p[n] ?? ""));
  };
  const num = (n) => n.toLocaleString(settings.lang === "tr" ? "tr-TR" : "en-GB");
  const save = () => { try { chrome.storage.local.set({ settings }); } catch { /* the extension was updated; reload applies it */ } };

  const host = document.createElement("div");
  host.id = "idc-panel";
  host.style.cssText = "all:initial;position:fixed;top:0;right:0;z-index:2147483000;";
  const root = host.attachShadow({ mode: "open" });
  for (const e of ["keydown", "keyup", "keypress"]) host.addEventListener(e, (x) => x.stopPropagation()); // not Instagram shortcuts
  document.documentElement.append(host);

  const h = (tag, props = {}, ...kids) => {
    const e = document.createElement(tag);
    for (const [k, v] of Object.entries(props)) {
      if (v === false || v === null || v === undefined) continue;
      if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
      else if (k === "value" || k === "checked") e[k] = v;
      else e.setAttribute(k, v === true ? "" : v);
    }
    e.append(...kids.flat().filter((k) => k !== null && k !== undefined && k !== false));
    return e;
  };

  let queued = false;
  const draw = () => { if (!queued) { queued = true; setTimeout(() => { queued = false; render(); }, 60); } };
  const engine = new Engine({
    settings: () => settings, onChange: draw, timing: window.__idcTiming,
    onLog: (code, level, p = {}) => { ui.logs.unshift({ at: new Date(), code, level, p }); ui.logs.length = Math.min(ui.logs.length, 300); draw(); },
  });
  const logText = ({ code, p }) => t(`logs.${code}`, {
    ...p, ...(p.error && { error: t(`errors.${p.error}`, p) }), ...(p.type && { type: t(`types.${p.type}`) }), ...(p.mode && { mode: t(`job.${p.mode}`) }),
    ...(p.reason && { reason: t(`${code === "history_incomplete" ? "incomplete" : "reasons"}.${p.reason}`) }),
  });

  function strip(a) {
    const all = a.strip ||= [...a.known]; // the original order, so removed messages keep their place
    const step = Math.max(1, 312 / all.length), NS = "http://www.w3.org/2000/svg";
    const svg = document.createElementNS(NS, "svg");
    svg.setAttribute("viewBox", "0 0 312 64"); svg.setAttribute("preserveAspectRatio", "none"); svg.setAttribute("role", "img");
    svg.setAttribute("aria-label", t("ui.strip"));
    const every = Math.ceil(all.length / 312);
    all.forEach((m, i) => {
      if (i % every) return;
      const r = document.createElementNS(NS, "rect"), up = m.owner === "incoming", tall = m.type === "text" ? 15 : 24;
      const w = Math.min(7, Math.max(0.8, step * every * 0.72));
      for (const [k, v] of Object.entries({ x: (i / every) * Math.min(9, step * every), y: up ? 31 - tall : 33, width: w, height: tall })) r.setAttribute(k, v);
      r.setAttribute("class", up ? "theirs" : m.status === "unsent" ? "gone" : m.status === "failed" || m.status === "skipped" ? "bad" : "mine");
      svg.append(r);
    });
    return svg;
  }

  const button = (label, onclick, cls = "", disabled = false) => h("button", { type: "button", class: cls, disabled, onclick }, label);
  const start = (types, real, count) => { ui.asking = 0; ui.real = false; engine.cleanup(types, real, count); };

  function chatPart() {
    const a = engine.analysis, here = threadId(), busy = engine.busy;
    const live = busy && engine.job.kind === "analysis";
    if (!a || live || (a.thread !== here && !busy)) return [
      h("p", {}, here ? t("ui.ready") : t("ui.pick")),
      button(t("ui.analyse"), () => engine.analyse(), "primary", !here || busy),
    ];
    const known = [...a.known, ...a.gone], mine = known.filter((m) => m.owner === "outgoing"), targets = engine.targets(ui.types);
    const count = (k) => a.known.filter((m) => m.type === k && m.eligible && m.status !== "skipped").length;
    const stat = (label, n) => h("div", {}, h("dt", {}, t(label)), h("dd", {}, num(n)));
    return [
      h("h2", {}, a.name, a.username ? h("small", {}, a.username) : null),
      h("p", { class: a.reason ? "warn" : "soft" }, a.reason ? `${t("ui.partial")} ${t(`incomplete.${a.reason}`)}` : t("ui.full"),
        a.oldest ? ` ${t("ui.oldest", { date: a.oldest })}` : ""),
      strip(a),
      h("dl", {}, stat("ui.found", known.length), stat("ui.mine", mine.length), stat("ui.can", TYPES.reduce((n, k) => n + count(k), 0)), stat("ui.gone", a.gone.length)),
      h("fieldset", { disabled: busy }, h("legend", {}, t("ui.types")), h("div", { class: "types" }, TYPES.map((k) => {
        const n = count(k);
        return h("label", { class: n ? "" : "off" }, h("input", {
          type: "checkbox", disabled: !n, checked: n > 0 && ui.types.includes(k),
          onchange: (e) => { ui.types = e.target.checked ? [...ui.types, k] : ui.types.filter((x) => x !== k); ui.asking = 0; draw(); },
        }), h("span", {}, t(`types.${k}`)), h("b", {}, num(n)));
      }))),
      h("fieldset", { disabled: busy }, h("legend", {}, t("ui.mode")), [false, true].map((v) => h("label", { class: "mode" }, h("input", {
        type: "radio", name: "mode", checked: ui.real === v, onchange: () => { ui.real = v; ui.asking = 0; draw(); },
      }), h("span", {}, h("b", {}, t(v ? "ui.real" : "ui.dry")), t(v ? "ui.real_note" : "ui.dry_note"))))),
      ui.asking ? ask(targets) : h("div", { class: "row" },
        button(t(ui.real ? "ui.go_real" : "ui.go_dry", { count: targets.length }), () => { if (ui.real) { ui.asking = targets.length; draw(); } else start(ui.types, false); },
          ui.real ? "danger" : "primary", busy || !targets.length),
        button(t("ui.again"), () => engine.analyse(), "", busy)),
      settings.limit && !busy ? h("p", { class: "soft" }, t("ui.limited", { count: settings.limit })) : null,
    ];
  }
  function ask(targets) {
    const go = button(t("ui.confirm"), () => start(ui.types, true, targets.length), "danger", true);
    const field = h("input", { inputmode: "numeric", autocomplete: "off", id: "count", oninput: (e) => { go.disabled = e.target.value.trim() !== String(targets.length); } });
    setTimeout(() => field.focus(), 0);
    return h("div", { class: "ask", role: "alertdialog", "aria-label": t("ui.ask") }, h("h2", {}, t("ui.ask")),
      h("p", {}, t("ui.ask_body", { count: targets.length, name: engine.analysis.name })),
      h("label", { for: "count" }, t("ui.type_count", { count: String(targets.length) })), field,
      h("div", { class: "row" }, go, button(t("ui.cancel"), () => { ui.asking = 0; draw(); })));
  }
  function jobPart() {
    const j = engine.job;
    if (!j) return null;
    const state = !engine.busy ? `job.${j.status}` : engine.stopping ? "job.stopping" : engine.paused ? "job.paused" : j.hidden ? "job.hidden" : "job.running";
    return h("section", { class: `job ${j.status}` },
      h("p", { role: "status" }, h("b", {}, t(`job.${j.kind}`)), " ", t(state)),
      j.kind === "analysis" ? (engine.busy ? h("p", { class: "soft" }, t("job.count", { count: j.found })) : null) : [
        h("progress", { max: j.total || 1, value: j.processed, "aria-label": t(`job.${j.kind}`) }),
        h("p", { class: "soft" }, t("job.result", { ok: j.succeeded, skipped: j.skipped, failed: j.failed, total: j.total }))],
      j.error ? h("p", { class: "error", role: "alert" }, t(`errors.${j.error.code}`, j.error.params)) : null,
      engine.busy ? h("div", { class: "row" },
        engine.paused ? button(t("job.resume"), () => engine.resume()) : button(t("job.pause"), () => engine.pause(), "", engine.stopping),
        button(t("job.stop"), () => engine.stop(), "danger", engine.stopping)) : null);
  }
  function settingsPart() {
    const field = (key, min, max) => h("label", {}, h("span", {}, t(`ui.${key}`)), h("input", {
      type: "number", min, max, value: settings[key], disabled: engine.busy,
      onchange: (e) => { settings[key] = Math.min(max, Math.max(min, Math.round(Number(e.target.value)) || min)); ui.asking = 0; save(); draw(); },
    }));
    return h("details", { open: ui.settings, ontoggle: (e) => { ui.settings = e.target.open; } }, h("summary", {}, t("ui.settings")), field("limit", 0, 100000), field("delay", 2, 120));
  }
  function logPart() {
    const time = (d) => d.toLocaleTimeString(settings.lang === "tr" ? "tr-TR" : "en-GB");
    return h("details", { open: ui.log, ontoggle: (e) => { ui.log = e.target.open; } }, h("summary", {}, t("ui.log")),
      ui.logs.length ? h("ul", {}, ui.logs.map((l) => h("li", { class: l.level }, h("time", {}, time(l.at)), h("span", {}, logText(l))))) : h("p", { class: "soft" }, t("ui.no_log")));
  }

  const style = h("style", {}, window.__idcStyle), view = h("div");
  root.append(style, view);
  function render() {
    host.hidden = false;
    host.style.display = location.pathname.startsWith("/direct") || engine.busy ? "block" : "none";
    if (ui.asking && root.activeElement?.id === "count" && ui.drawnAsk) return; // keep what is being typed
    ui.drawnAsk = !!ui.asking;
    const focus = root.activeElement && [...root.querySelectorAll("button,input,summary")].indexOf(root.activeElement);
    const top = root.querySelector(".panel")?.scrollTop || 0;
    view.replaceChildren(!ui.open
      ? h("button", { type: "button", class: "tab", onclick: () => { ui.open = true; draw(); } }, engine.busy ? t(`job.${engine.job.kind}`) : "DM Cleaner")
      : h("div", { class: "panel", role: "region", "aria-label": "Instagram DM Cleaner", lang: settings.lang },
        h("header", {}, h("h1", {}, "DM Cleaner"),
          h("div", { class: "langs", role: "group", "aria-label": t("ui.language") }, ["tr", "en"].map((l) => h("button", {
            type: "button", "aria-pressed": String(l === settings.lang), onclick: () => { settings.lang = l; save(); draw(); } }, l.toUpperCase()))),
          button(t("ui.hide"), () => { ui.open = false; draw(); }, "quiet")),
        jobPart(), h("section", {}, chatPart()), settingsPart(), logPart()));
    const panel = root.querySelector(".panel");
    if (panel) panel.scrollTop = top;
    if (focus >= 0 && focus !== null && !ui.asking) root.querySelectorAll("button,input,summary")[focus]?.focus({ preventScroll: true });
  }

  try {
    chrome.storage.local.get("settings", (got) => { Object.assign(settings, got?.settings); render(); });
    chrome.runtime.onMessage.addListener((m, _, reply) => { if (m === "toggle") { ui.open = !ui.open; render(); reply(location.pathname.startsWith("/direct")); } });
  } catch { render(); }
  let path = location.pathname;
  setInterval(() => { if (path !== location.pathname) { path = location.pathname; ui.asking = 0; draw(); } }, 400);
  addEventListener("beforeunload", (e) => { if (engine.busy) e.preventDefault(); });
})();
