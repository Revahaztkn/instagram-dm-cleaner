import { useCallback, useEffect, useState, type FormEvent } from "react";
import {
  get, isActive, post, put, TARGET_TYPES, type Conversation, type LogRow, type MessageRow, type MessageType,
  type Session, type Settings, type Ticket,
} from "./api";
import { Dialog, Empty, jobDetail, PageHead, Progress, Stats, Strip, useDescribe } from "./components";
import { useI18n, type Lang } from "./i18n";
import { useStore, type Page } from "./store";

const finishedKey = (s: ReturnType<typeof useStore>["state"]) =>
  s?.job ? `${s.job.started_at}${s.job.kind}${s.job.status}` : "";

export function Overview() {
  const { t, date } = useI18n();
  const { state, go } = useStore();
  const describe = useDescribe();
  const [logs, setLogs] = useState<LogRow[]>([]);
  const key = finishedKey(state);
  useEffect(() => {
    get<LogRow[]>("/logs?size=6").then(setLogs).catch(() => {});
  }, [key]);

  const connected = state?.account === "logged_in";
  const steps: [Page, string, boolean][] = [
    ["connection", "step_connect", connected],
    ["conversations", "step_select", !!state?.conversation],
    ["analysis", "step_analyse", !!state?.analysis],
    ["cleanup", "step_clean", !!state?.analysis && state.analysis.unsent > 0 && state.analysis.eligible === 0],
  ];
  const next = steps.findIndex((s) => !s[2]);
  return (
    <>
      <PageHead title={state?.conversation?.display_name ?? t("overview.none_title")}
        lead={state?.conversation ? (state.conversation.username ?? undefined) : t("overview.none_body")} />
      <Strip />
      <Stats />
      <div className="columns">
        <section>
          <h2>{t("overview.steps")}</h2>
          <ol className="steps">
            {steps.map(([page, label, done], i) => (
              <li key={page} className={done ? "done" : i === next ? "next" : ""}>
                <button className="link" onClick={() => go(page)}>{t(`overview.${label}`)}</button>
                <span>{t(done ? "overview.done" : i === next ? "overview.next" : "overview.waiting")}</span>
              </li>
            ))}
          </ol>
        </section>
        <section>
          <h2>{t("overview.recent")}</h2>
          {logs.length === 0 && <p className="muted">{t("overview.no_recent")}</p>}
          <ul className="recent">
            {logs.map((l) => (
              <li key={l.id} className={`level-${l.level}`}>
                <span>{describe.log(l)}</span>
                <time dateTime={l.ts}>{date(l.ts)}</time>
              </li>
            ))}
          </ul>
        </section>
      </div>
    </>
  );
}

export function Connection() {
  const { t } = useI18n();
  const { state, run, go } = useStore();
  const open = state?.account !== "disconnected";
  const busy = isActive(state?.job);
  return (
    <>
      <PageHead title={t("connection.title")} lead={t("connection.lead")} />
      <dl className="facts">
        <div><dt>{t("connection.status")}</dt><dd><Account /></dd></div>
        <div><dt>{t("connection.user")}</dt><dd>{state?.username ?? t("connection.unknown_user")}</dd></div>
      </dl>
      <div className="actions">
        {open ? (
          <>
            <button className="primary" onClick={() => (state?.account === "logged_in" ? go("conversations") : run(() => post("/browser/show")))}>
              {t(state?.account === "logged_in" ? "analysis.choose_chat" : "connection.show")}
            </button>
            {state?.account === "logged_in" && <button onClick={() => run(() => post("/browser/show"))}>{t("connection.show")}</button>}
            <button disabled={busy} onClick={() => run(() => post("/browser/disconnect"))}>{t("connection.disconnect")}</button>
          </>
        ) : (
          <button className="primary" disabled={busy} onClick={() => run(() => post("/browser/connect"))}>{t("connection.connect")}</button>
        )}
      </div>
      <section>
        <h2>{t("connection.how")}</h2>
        <ol className="prose">{[1, 2, 3, 4].map((n) => <li key={n}>{t(`connection.how${n}`)}</li>)}</ol>
        <p className="muted">{t("connection.keep")}</p>
      </section>
    </>
  );
}

export function Account() {
  const { t } = useI18n();
  const account = useStore().state?.account ?? "disconnected";
  const tone = account === "logged_in" ? "good" : ["disconnected", "loading"].includes(account) ? "idle" : "warn";
  return <span className={`account ${tone}`}>{t(`account.${account}`)}</span>;
}

export function Conversations() {
  const { t } = useI18n();
  const { state, run, go } = useStore();
  const [rows, setRows] = useState<Conversation[] | null>(null);
  const [query, setQuery] = useState("");
  const key = finishedKey(state);
  useEffect(() => {
    let live = true;
    get<Conversation[]>(`/conversations?search=${encodeURIComponent(query)}`).then((r) => live && setRows(r)).catch(() => {});
    return () => {
      live = false;
    };
  }, [query, key]);
  const busy = isActive(state?.job);
  const open = state?.account !== "disconnected";
  const some = !!rows?.length || !!query;
  return (
    <>
      <PageHead title={t("conversations.title")} lead={t("conversations.lead")}>
        {some && <button disabled={busy || !open} onClick={() => run(() => post("/conversations/discover"))}>{t("conversations.refresh")}</button>}
        {state?.conversation && <button className="primary" onClick={() => go("analysis")}>{t("conversations.go_analysis")}</button>}
      </PageHead>
      {!some ? (
        <Empty title={t("conversations.empty_title")} body={t(open ? "conversations.empty_body" : "conversations.need_connection")}>
          {open ? (
            <button className="primary" disabled={busy} onClick={() => run(() => post("/conversations/discover"))}>{t("conversations.discover")}</button>
          ) : (
            <button className="primary" onClick={() => go("connection")}>{t("nav.connection")}</button>
          )}
        </Empty>
      ) : (
        <>
          <div className="toolbar">
            <input type="search" value={query} onChange={(e) => setQuery(e.target.value)} placeholder={t("conversations.search")} aria-label={t("conversations.search")} />
            <span className="muted">{t("conversations.count", { count: rows?.length ?? 0 })}</span>
          </div>
          {rows?.length === 0 ? <p className="muted">{t("conversations.no_match", { query })}</p> : (
            <div className="table-wrap">
              <table>
                <thead><tr><th>{t("conversations.name")}</th><th>{t("conversations.username")}</th><th /></tr></thead>
                <tbody>
                  {rows?.map((c) => {
                    const chosen = c.id === state?.conversation?.id;
                    return (
                      <tr key={c.id} className={chosen ? "chosen" : ""}>
                        <td>{c.display_name}{!!c.duplicate && <small className="warn-text">{t("conversations.duplicate")}</small>}</td>
                        <td className={c.username ? "" : "muted"}>{c.username ?? t("conversations.username_unknown")}</td>
                        <td className="end">
                          {chosen ? <span className="chosen-mark">{t("conversations.selected")}</span> : (
                            <button disabled={busy || !open} onClick={() => run(() => post(`/conversations/${c.id}/select`))}
                              aria-label={`${t("conversations.select")}: ${c.display_name}`}>{t("conversations.select")}</button>
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </>
      )}
    </>
  );
}

export function AnalysisPage() {
  const { t, num, date } = useI18n();
  const { state, run, go } = useStore();
  const a = state?.analysis;
  const conv = state?.conversation;
  const busy = isActive(state?.job);
  if (!conv)
    return (
      <>
        <PageHead title={t("analysis.title")} lead={t("analysis.lead")} />
        <Empty body={t("analysis.need_chat")}><button className="primary" onClick={() => go("conversations")}>{t("analysis.choose_chat")}</button></Empty>
      </>
    );
  const types = [...TARGET_TYPES, "unknown" as MessageType].filter((k) => a && (a.types[k].outgoing || a.types[k].incoming));
  const reasons = Object.entries(a?.reasons ?? {}).filter(([k]) => k !== "incoming");
  return (
    <>
      <PageHead title={t("analysis.title")} lead={t("analysis.lead")}>
        <button className={a ? "" : "primary"} disabled={busy} onClick={() => run(() => post("/analysis/start"))}>{t(a ? "analysis.again" : "analysis.start")}</button>
        {a && a.eligible > 0 && <button className="primary" onClick={() => go("cleanup")}>{t("analysis.go_cleanup")}</button>}
      </PageHead>
      <dl className="facts">
        <div><dt>{t("analysis.chat")}</dt><dd>{conv.display_name}{conv.username && <span className="muted"> {conv.username}</span>}</dd></div>
        {a && <div><dt>{t("analysis.when")}</dt><dd>{date(a.session.started_at)}</dd></div>}
        {a && <div><dt>{t("analysis.oldest")}</dt><dd>{a.session.oldest_label ?? t("analysis.oldest_none")}</dd></div>}
      </dl>
      {a && (
        <p className={`verdict ${a.session.history_complete ? "good" : "warn"}`}>
          {a.session.history_complete ? t("analysis.complete") : `${t("analysis.incomplete")} ${t(`incomplete.${a.session.incomplete_reason}`)}`}
        </p>
      )}
      <Strip />
      <Stats />
      {a && (
        <>
          <section>
            <h2>{t("analysis.categories")}</h2>
            <div className="table-wrap">
              <table>
                <thead><tr><th>{t("analysis.type")}</th>{(["incoming", "outgoing", "eligible", "unsent"] as const).map((k) => <th key={k} className="num">{t(`analysis.${k}`)}</th>)}</tr></thead>
                <tbody>
                  {types.map((k) => (
                    <tr key={k}>
                      <td>{t(`types.${k}`)}</td>
                      {(["incoming", "outgoing", "eligible", "unsent"] as const).map((c) => <td key={c} className="num">{num(a.types[k][c])}</td>)}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
          {reasons.length > 0 && (
            <section>
              <h2>{t("analysis.why")}</h2>
              <ul className="reasons">{reasons.map(([k, n]) => <li key={k}><span>{t(`reasons.${k}`)}</span><b>{num(n)}</b></li>)}</ul>
            </section>
          )}
          <Messages id={a.session.id} version={`${a.unsent}/${a.failed}/${a.skipped}`} />
        </>
      )}
    </>
  );
}

function Messages({ id, version }: { id: number; version: string }) {
  const { t, num } = useI18n();
  const [filter, setFilter] = useState({ owner: "", type: "", status: "" });
  const [page, setPage] = useState(0);
  const [data, setData] = useState<{ total: number; items: MessageRow[] }>({ total: 0, items: [] });
  const size = 25;
  useEffect(() => {
    let live = true;
    const q = new URLSearchParams({ ...filter, page: String(page), size: String(size) });
    get<typeof data>(`/analysis/${id}/messages?${q}`).then((d) => live && setData(d)).catch(() => {});
    return () => {
      live = false;
    };
  }, [id, version, filter, page]);
  const pick = (k: keyof typeof filter, group: string, all: string, values: string[]) => (
    <select aria-label={t(`analysis.${k}`)} value={filter[k]} onChange={(e) => { setFilter({ ...filter, [k]: e.target.value }); setPage(0); }}>
      <option value="">{t(`analysis.${all}`)}</option>
      {values.map((v) => <option key={v} value={v}>{t(`${group}.${v}`)}</option>)}
    </select>
  );
  const pages = Math.max(1, Math.ceil(data.total / size));
  return (
    <section>
      <h2>{t("analysis.messages")}</h2>
      <p className="muted">{t("analysis.messages_note")}</p>
      <div className="toolbar">
        {pick("owner", "owners", "all_owners", ["outgoing", "incoming", "ambiguous"])}
        {pick("type", "types", "all_types", [...TARGET_TYPES, "unknown"])}
        {pick("status", "statuses", "all_statuses", ["pending", "verified", "unsent", "skipped", "failed"])}
      </div>
      {data.items.length === 0 ? <p className="muted">{t("analysis.no_rows")}</p> : (
        <>
          <div className="table-wrap">
            <table>
              <thead><tr><th className="num">{t("analysis.position")}</th><th>{t("analysis.owner")}</th><th>{t("analysis.type")}</th><th>{t("analysis.status")}</th><th>{t("analysis.reason")}</th></tr></thead>
              <tbody>
                {data.items.map((m) => (
                  <tr key={m.id}>
                    <td className="num">{num(m.position + 1)}</td>
                    <td className={m.owner === "outgoing" ? "mine" : ""}>{t(`owners.${m.owner}`)}</td>
                    <td>{t(`types.${m.type}`)}</td>
                    <td className={`status-${m.status}`}>{t(`statuses.${m.status}`)}</td>
                    <td className="muted">{m.reason ? t(`reasons.${m.reason}`) : ""}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="pager">
            <button disabled={page === 0} onClick={() => setPage(page - 1)}>{t("analysis.prev")}</button>
            <span>{t("analysis.page", { page: page + 1, pages })}</span>
            <button disabled={page + 1 >= pages} onClick={() => setPage(page + 1)}>{t("analysis.next")}</button>
          </div>
        </>
      )}
    </section>
  );
}

export function Cleanup() {
  const { t, num } = useI18n();
  const { state, run, go } = useStore();
  const [types, setTypes] = useState<MessageType[]>(TARGET_TYPES);
  const [dry, setDry] = useState(true); // dry run every time the page is opened
  const [ticket, setTicket] = useState<Ticket | null>(null);
  const [typed, setTyped] = useState("");
  const a = state?.analysis;
  const job = state?.job;
  const busy = isActive(job);
  if (!a || !state?.conversation)
    return (
      <>
        <PageHead title={t("cleanup.title")} lead={t("cleanup.lead")} />
        <Empty body={t("cleanup.need_analysis")}><button className="primary" onClick={() => go("analysis")}>{t("cleanup.go_analysis")}</button></Empty>
      </>
    );
  const chosen = types.filter((k) => a.types[k].eligible > 0);
  const count = chosen.reduce((n, k) => n + a.types[k].eligible, 0);
  const mine = job && (job.kind === "dry_run" || job.kind === "unsend") ? job : null;
  const close = () => { setTicket(null); setTyped(""); };
  const prepare = async () => {
    const got = await run(() => post<Ticket>("/cleanup/prepare", { types: chosen }));
    if (got) setTicket(got);
  };
  const start = async (e: FormEvent) => {
    e.preventDefault();
    if (!ticket) return;
    const body = { token: ticket.token, dry_run: dry, confirm_count: dry ? null : Number(typed) };
    close();
    await run(() => post("/cleanup/start", body));
    setDry(true);
  };
  return (
    <>
      <PageHead title={t("cleanup.title")} lead={t("cleanup.lead")} />
      <Strip />
      <section>
        <h2>{t("cleanup.progress")}</h2>
        {!mine ? <p className="muted">{t("job.none")}</p> : (
          <div className="run">
            <p><strong>{t(`job.${mine.kind}`)}</strong> <span>{t(`job.${mine.status}`)}{busy ? `, ${jobDetail(mine, t)}` : ""}</span></p>
            <Progress job={mine} />
            <dl className="facts">
              <div><dt>{t(mine.kind === "unsend" ? "job.ok_real" : "job.ok_dry")}</dt><dd>{num(mine.counts.succeeded ?? 0)}</dd></div>
              <div><dt>{t("job.skipped")}</dt><dd>{num(mine.counts.skipped ?? 0)}</dd></div>
              <div><dt>{t("job.failed_count")}</dt><dd>{num(mine.counts.failed ?? 0)}</dd></div>
            </dl>
          </div>
        )}
      </section>
      <fieldset disabled={busy}>
        <legend>{t("cleanup.what")}</legend>
        <div className="checks">
          {TARGET_TYPES.map((k) => {
            const n = a.types[k].eligible;
            return (
              <label key={k} className={n ? "" : "off"}>
                <input type="checkbox" disabled={!n} checked={!!n && types.includes(k)}
                  onChange={(e) => setTypes(e.target.checked ? [...types, k] : types.filter((x) => x !== k))} />
                <span>{t(`types.${k}`)}</span><b>{num(n)}</b>
              </label>
            );
          })}
        </div>
      </fieldset>
      <fieldset disabled={busy}>
        <legend>{t("cleanup.mode")}</legend>
        <div className="modes">
          {[true, false].map((v) => (
            <label key={String(v)} className={v ? "" : "real"}>
              <input type="radio" name="mode" checked={dry === v} onChange={() => setDry(v)} />
              <span><b>{t(v ? "cleanup.dry" : "cleanup.real")}</b>{t(v ? "cleanup.dry_note" : "cleanup.real_note")}</span>
            </label>
          ))}
        </div>
      </fieldset>
      <div className="launch">
        <p>{count ? <>{t("cleanup.selected")}: <b>{num(count)}</b></> : t("cleanup.nothing")}</p>
        <button className={dry ? "primary" : "danger solid"} disabled={busy || !count} onClick={prepare}>{t(dry ? "cleanup.start_dry" : "cleanup.start_real")}</button>
      </div>
      {ticket && (
        <Dialog title={t(dry ? "cleanup.confirm_dry" : "cleanup.confirm_real")} onClose={close}>
          <form onSubmit={start}>
            <dl className="facts">
              <div><dt>{t("cleanup.confirm_chat")}</dt><dd>{ticket.conversation.display_name}{ticket.conversation.username && <span className="muted"> {ticket.conversation.username}</span>}</dd></div>
              <div><dt>{t("cleanup.confirm_count")}</dt><dd>{num(ticket.count)}</dd></div>
            </dl>
            <p>{t(dry ? "cleanup.confirm_dry_body" : "cleanup.confirm_real_body")}</p>
            {ticket.count < count && <p className="muted">{t("cleanup.limit", { count: ticket.count })}</p>}
            {!ticket.history_complete && <p className="warn-text">{t("cleanup.confirm_incomplete")}</p>}
            {!dry && (
              <label className="field">
                <span>{t("cleanup.type_count", { count: String(ticket.count) })}</span>
                <input inputMode="numeric" autoComplete="off" autoFocus value={typed} onChange={(e) => setTyped(e.target.value.trim())} />
              </label>
            )}
            <div className="actions">
              <button className={dry ? "primary" : "danger solid"} disabled={!dry && typed !== String(ticket.count)}>{t(dry ? "cleanup.start_dry" : "cleanup.start_real")}</button>
              <button type="button" onClick={close}>{t("cleanup.cancel")}</button>
            </div>
          </form>
        </Dialog>
      )}
    </>
  );
}

export function Logs() {
  const { t, date } = useI18n();
  const { state } = useStore();
  const describe = useDescribe();
  const [sessions, setSessions] = useState<Session[]>([]);
  const [logs, setLogs] = useState<LogRow[]>([]);
  const [more, setMore] = useState(false);
  const [level, setLevel] = useState("");
  const [session, setSession] = useState<number | null>(null);
  const key = `${finishedKey(state)}${state?.job?.processed ?? ""}`;
  const size = 50;
  const load = useCallback(async (before?: number) => {
    const q = new URLSearchParams({ level, size: String(size) });
    if (session) q.set("session_id", String(session));
    if (before) q.set("before", String(before));
    const rows = await get<LogRow[]>(`/logs?${q}`);
    setLogs((old) => (before ? [...old, ...rows] : rows));
    setMore(rows.length === size);
  }, [level, session]);
  useEffect(() => {
    load().catch(() => {});
    get<Session[]>("/sessions").then(setSessions).catch(() => {});
  }, [load, key]);
  return (
    <>
      <PageHead title={t("logsPage.title")} lead={t("logsPage.lead")} />
      <section>
        <h2>{t("logsPage.sessions")}</h2>
        {sessions.length === 0 ? <p className="muted">{t("logsPage.empty")}</p> : (
          <div className="table-wrap short">
            <table>
              <thead><tr><th>{t("logsPage.time")}</th><th>{t("logsPage.kind")}</th><th>{t("logsPage.chat")}</th><th>{t("logsPage.status")}</th><th>{t("logsPage.result")}</th><th /></tr></thead>
              <tbody>
                {sessions.map((s) => (
                  <tr key={s.id} className={s.id === session ? "chosen" : ""}>
                    <td>{date(s.started_at)}</td><td>{t(`job.${s.kind}`)}</td><td>{s.display_name}</td>
                    <td className={s.status === "failed" ? "status-failed" : ""}>{t(`job.${s.status}`)}</td>
                    <td>{s.kind === "analysis" ? t("logsPage.result_analysis", { count: s.target_count }) : t("logsPage.result_run", { ok: s.succeeded, skipped: s.skipped, failed: s.failed })}</td>
                    <td className="end"><button className="quiet" onClick={() => setSession(s.id)}>{t("logsPage.view")}</button></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
      <section>
        <h2>{session ? t("logsPage.filtered", { id: session }) : t("logsPage.events")}</h2>
        <div className="toolbar">
          <select aria-label={t("logsPage.level")} value={level} onChange={(e) => setLevel(e.target.value)}>
            <option value="">{t("logsPage.all")}</option>
            {["info", "success", "warning", "error"].map((l) => <option key={l} value={l}>{t(`logsPage.${l}`)}</option>)}
          </select>
          {session && <button onClick={() => setSession(null)}>{t("logsPage.clear_filter")}</button>}
        </div>
        {logs.length === 0 ? <p className="muted">{t("logsPage.empty")}</p> : (
          <div className="table-wrap">
            <table>
              <thead><tr><th>{t("logsPage.time")}</th><th>{t("logsPage.level")}</th><th>{t("logsPage.event")}</th></tr></thead>
              <tbody>
                {logs.map((l) => (
                  <tr key={l.id}><td className="nowrap">{date(l.ts)}</td><td className={`level-${l.level}`}>{t(`logsPage.${l.level}`)}</td><td>{describe.log(l)}</td></tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {more && <button onClick={() => load(logs[logs.length - 1].id).catch(() => {})}>{t("logsPage.more")}</button>}
      </section>
    </>
  );
}

export function SettingsPage() {
  const { t, lang, setLang } = useI18n();
  const { state, run, setNotice } = useStore();
  const [form, setForm] = useState<Record<"action_delay" | "max_per_run" | "max_failures", string> | null>(null);
  const [asking, setAsking] = useState(false);
  useEffect(() => {
    get<Settings>("/settings").then((s) => setForm({
      action_delay: String(s.action_delay), max_per_run: String(s.max_per_run), max_failures: String(s.max_failures),
    })).catch(() => {});
  }, []);
  const save = async (e: FormEvent) => {
    e.preventDefault();
    if (form && (await run(() => put("/settings", Object.fromEntries(Object.entries(form).map(([k, v]) => [k, Number(v)]))))))
      setNotice({ tone: "ok", key: "settings.saved" });
  };
  const clear = async () => {
    setAsking(false);
    if (await run(() => post("/history/clear"))) setNotice({ tone: "ok", key: "settings.cleared" });
  };
  const field = (k: keyof NonNullable<typeof form>, name: string, min: number, max: number, step: number) => (
    <label className="field">
      <span>{t(`settings.${name}`)}</span>
      <input type="number" required min={min} max={max} step={step} value={form?.[k] ?? ""} onChange={(e) => form && setForm({ ...form, [k]: e.target.value })} />
      <small>{t(`settings.${name}_note`)}</small>
    </label>
  );
  return (
    <>
      <PageHead title={t("settings.title")} />
      <form className="settings" onSubmit={save}>
        <label className="field">
          <span>{t("settings.language")}</span>
          <select value={lang} onChange={(e) => setLang(e.target.value as Lang)}>
            <option value="tr" lang="tr">Türkçe</option>
            <option value="en" lang="en">English</option>
          </select>
        </label>
        {field("action_delay", "delay", 2, 120, 0.5)}
        {field("max_per_run", "limit", 0, 100000, 1)}
        {field("max_failures", "failures", 1, 20, 1)}
        <div className="actions"><button className="primary" disabled={!form}>{t("settings.save")}</button></div>
      </form>
      <section>
        <h2>{t("settings.data")}</h2>
        <p className="muted">{t("settings.data_note")}</p>
        <button className="danger" disabled={isActive(state?.job)} onClick={() => setAsking(true)}>{t("settings.clear")}</button>
      </section>
      {asking && (
        <Dialog title={t("settings.clear_title")} onClose={() => setAsking(false)}>
          <p>{t("settings.data_note")}</p>
          <div className="actions">
            <button className="danger solid" onClick={clear}>{t("settings.clear")}</button>
            <button onClick={() => setAsking(false)}>{t("settings.cancel")}</button>
          </div>
        </Dialog>
      )}
    </>
  );
}
