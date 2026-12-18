import { useEffect, useRef, useState, type ReactNode } from "react";
import { get, isActive, post, type ApiErrorBody, type Job, type LogRow, type Mark } from "./api";
import { useI18n } from "./i18n";
import { useStore } from "./store";

/** Log parameters that are themselves codes are translated before being inserted. */
export function useDescribe() {
  const { t } = useI18n();
  const error = (e: ApiErrorBody) => t(`errors.${e.code}`, e.params);
  const log = (row: LogRow) => {
    const p: Record<string, unknown> = { ...row.params };
    if (p.error) p.error = t(`errors.${p.error}`, p);
    if (p.reason) p.reason = t(`${row.code === "history_incomplete" ? "incomplete" : "reasons"}.${p.reason}`);
    if (p.type) p.type = t(`types.${p.type}`);
    if (p.mode) p.mode = t(`job.${p.mode}`);
    return t(`logs.${row.code}`, p);
  };
  return { error, log };
}

export function PageHead({ title, lead, children }: { title: string; lead?: string; children?: ReactNode }) {
  return (
    <header className="page-head">
      <div>
        <h1>{title}</h1>
        {lead && <p>{lead}</p>}
      </div>
      {children && <div className="actions">{children}</div>}
    </header>
  );
}

export function Stats() {
  const { t, num } = useI18n();
  const { state } = useStore();
  const a = state?.analysis;
  const live = isActive(state?.job) && state.job.kind === "analysis" ? state.job.counts : null;
  const keys = ["discovered", "outgoing", "eligible", "unsent", "skipped", "failed"] as const;
  return (
    <dl className="stats">
      {keys.map((k) => (
        <div key={k} title={t(`stats.${k}_tip`)} className={`stat-${k}`}>
          <dt>{t(`stats.${k}`)}</dt>
          <dd>{num(live ? (live[k] ?? 0) : (a?.[k] ?? 0))}</dd>
        </div>
      ))}
    </dl>
  );
}

/** The whole conversation at a glance: theirs above the line, yours below, oldest on the left. */
export function Strip() {
  const { t, num } = useI18n();
  const { state } = useStore();
  const canvas = useRef<HTMLCanvasElement>(null);
  const [marks, setMarks] = useState<Mark[]>([]);
  const [width, setWidth] = useState(0);
  const a = state?.analysis;
  const id = a?.session.id;
  const version = `${a?.unsent}/${a?.failed}/${a?.skipped}`;

  useEffect(() => {
    if (!id) return setMarks([]);
    let live = true;
    get<Mark[]>(`/analysis/${id}/strip`).then((m) => live && setMarks(m)).catch(() => {});
    return () => {
      live = false;
    };
  }, [id, version]);

  useEffect(() => {
    const el = canvas.current;
    if (!el || typeof ResizeObserver === "undefined") return;
    const o = new ResizeObserver(() => setWidth(el.clientWidth));
    o.observe(el);
    return () => o.disconnect();
  }, [marks.length > 0]);

  useEffect(() => {
    const el = canvas.current;
    const ctx = el?.getContext("2d");
    if (!el || !ctx || !width) return;
    const dpr = window.devicePixelRatio || 1;
    const h = el.clientHeight;
    el.width = width * dpr;
    el.height = h * dpr;
    ctx.scale(dpr, dpr);
    const css = getComputedStyle(el);
    const colour = (n: string) => css.getPropertyValue(n).trim();
    const step = Math.max(2, Math.min(9, width / marks.length));
    const slots = Math.min(marks.length, Math.floor(width / step));
    const mid = h / 2;
    const size: Record<string, number> = { text: 0.5, voice: 0.6, photo: 0.82, video: 0.9, post: 0.82, reel: 0.95, other: 0.7, unknown: 0.35 };
    for (let s = 0; s < slots; s++) {
      // Long chats: several messages share a slot, and the slot shows their average.
      const group = marks.slice(Math.floor((s * marks.length) / slots), Math.floor(((s + 1) * marks.length) / slots));
      const x = s * step;
      const w = Math.max(1, step - (step > 4 ? 2 : 1));
      const lane = (items: Mark[], up: boolean, fill: string) => {
        if (!items.length) return;
        const len = (mid - 5) * (items.reduce((n, m) => n + (size[m[1]] ?? 0.5), 0) / group.length);
        ctx.fillStyle = fill;
        ctx.fillRect(x, up ? mid - 2 - len : mid + 2, w, len);
      };
      lane(group.filter((m) => m[0] === "i"), true, colour("--theirs"));
      const own = group.filter((m) => m[0] !== "i");
      const gone = own.filter((m) => m[3] === "unsent").length;
      const bad = own.filter((m) => m[3] === "skipped" || m[3] === "failed").length;
      const kept = own.length - gone - bad;
      lane(own, false, colour(gone > kept + bad ? "--gone" : bad > kept ? "--problem" : "--mine"));
    }
    ctx.fillStyle = colour("--line");
    ctx.fillRect(0, mid - 0.5, width, 1);
  }, [marks, width]);

  if (!a || !marks.length) return null;
  return (
    <figure className="strip">
      <figcaption>
        <h2>{t("strip.title")}</h2>
        <ul className="legend">
          {(["theirs", "mine", "gone", "problem"] as const).map((k) => (
            <li key={k} className={`key-${k}`}>{t(`strip.${k}`)}</li>
          ))}
        </ul>
      </figcaption>
      <canvas ref={canvas} role="img" aria-label={t("strip.aria", { mine: a.outgoing, theirs: a.incoming, gone: a.unsent })} />
      <div className="strip-ends">
        <span>{t("strip.oldest")}</span>
        <span>{num(marks.length)}</span>
        <span>{t("strip.newest")}</span>
      </div>
    </figure>
  );
}

export function JobControls({ job }: { job: Job }) {
  const { t } = useI18n();
  const { run } = useStore();
  return (
    <div className="actions">
      {job.status === "paused" ? (
        <button onClick={() => run(() => post("/job/resume"))}>{t("job.resume")}</button>
      ) : (
        <button disabled={job.status !== "running"} onClick={() => run(() => post("/job/pause"))}>{t("job.pause")}</button>
      )}
      <button className="danger" disabled={job.status === "stopping"} onClick={() => run(() => post("/job/stop"))}>
        {t("job.stop")}
      </button>
    </div>
  );
}

export function jobDetail(job: Job, t: ReturnType<typeof useI18n>["t"]): string {
  if (job.status === "paused" || job.status === "stopping") return t(`job.${job.status}`);
  if (job.kind === "analysis" && job.counts.discovered) return t("job.found", { count: job.counts.discovered });
  if (job.kind === "discover" && job.counts.conversations) return t("job.chats", { count: job.counts.conversations });
  if (job.total) return t("job.progress", { done: job.processed, total: job.total });
  return t(`phase.${job.phase}`);
}

/** Always visible while something runs, so Stop is one click away on every page. */
export function JobBar() {
  const { t } = useI18n();
  const job = useStore().state?.job;
  if (!isActive(job)) return null;
  return (
    <section className={`jobbar ${job.status}`} aria-label={t(`job.${job.kind}`)}>
      <div className="jobbar-text">
        <strong>{t(`job.${job.kind}`)}</strong>
        <span role="status">{jobDetail(job, t)}</span>
      </div>
      <Progress job={job} />
      <JobControls job={job} />
    </section>
  );
}

export function Progress({ job }: { job: Job }) {
  const { t } = useI18n();
  return job.total ? (
    <progress max={job.total} value={job.processed} aria-label={t("cleanup.progress")} />
  ) : (
    <progress aria-label={t("cleanup.progress")} />
  );
}

export function NoticeBar() {
  const { t } = useI18n();
  const { notice, setNotice, offline } = useStore();
  const describe = useDescribe();
  if (offline) return <div className="notice error" role="alert"><p>{t("app.offline")}</p></div>;
  if (!notice) return null;
  return (
    <div className={`notice ${notice.tone}`} role={notice.tone === "error" ? "alert" : "status"}>
      <p>{notice.tone === "error" ? describe.error(notice.error) : t(notice.key)}</p>
      <button className="quiet" aria-label={t("job.dismiss")} title={t("job.dismiss")} onClick={() => setNotice(null)}>
        {t("app.close")}
      </button>
    </div>
  );
}

export function Empty({ title, body, children }: { title?: string; body: string; children?: ReactNode }) {
  return (
    <div className="empty">
      {title && <h2>{title}</h2>}
      <p>{body}</p>
      {children && <div className="actions">{children}</div>}
    </div>
  );
}

export function Dialog({ title, onClose, children }: { title: string; onClose: () => void; children: ReactNode }) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const d = ref.current;
    d?.showModal();
    return () => d?.close();
  }, []);
  return (
    <dialog ref={ref} aria-labelledby="dialog-title" onCancel={(e) => { e.preventDefault(); onClose(); }}>
      <h2 id="dialog-title">{title}</h2>
      {children}
    </dialog>
  );
}
