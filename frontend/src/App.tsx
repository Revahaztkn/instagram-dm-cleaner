import { useEffect, useRef } from "react";
import { put } from "./api";
import { JobBar, NoticeBar } from "./components";
import { I18nProvider, useI18n, type Lang } from "./i18n";
import { Account, AnalysisPage, Cleanup, Connection, Conversations, Logs, Overview, SettingsPage } from "./pages";
import { PAGES, StoreProvider, useStore } from "./store";

const VIEWS = {
  overview: Overview, connection: Connection, conversations: Conversations, analysis: AnalysisPage, cleanup: Cleanup,
  logs: Logs, settings: SettingsPage,
};

function Shell() {
  const { t, lang, setLang } = useI18n();
  const { state, page, offline } = useStore();
  const main = useRef<HTMLElement>(null);
  const first = useRef(true);
  useEffect(() => {
    document.title = `${t(`nav.${page}`)} | ${t("app.name")}`;
  }, [page, t]);
  useEffect(() => {
    if (first.current) first.current = false;
    else main.current?.focus();
  }, [page]);
  const View = VIEWS[page];
  return (
    <div className="shell">
      <a className="skip" href={`#${page}`} onClick={(e) => { e.preventDefault(); main.current?.focus(); }}>{t("app.skip")}</a>
      <aside>
        <p className="brand">{t("app.name")}</p>
        <nav aria-label={t("app.menu")}>
          {PAGES.map((p) => <a key={p} href={`#${p}`} aria-current={p === page ? "page" : undefined}>{t(`nav.${p}`)}</a>)}
        </nav>
      </aside>
      <div className="body">
        <div className="topbar">
          <Account />
          <span className="topbar-chat">{state?.conversation?.display_name}</span>
          <div className="langs" role="group" aria-label={t("app.language")}>
            {(["tr", "en"] as Lang[]).map((l) => (
              <button key={l} lang={l} aria-pressed={l === lang} title={l === "tr" ? "Türkçe" : "English"} onClick={() => setLang(l)}>{l.toUpperCase()}</button>
            ))}
          </div>
        </div>
        {state?.demo && <p className="demo">{t("app.demo")}</p>}
        <NoticeBar />
        <JobBar />
        <main ref={main} tabIndex={-1}>{state || offline ? <View /> : <p className="muted">{t("app.loading")}</p>}</main>
      </div>
    </div>
  );
}

const remember = (language: Lang) => void put("/settings", { language }).catch(() => {});

export function App() {
  return <I18nProvider onChange={remember}><StoreProvider><Shell /></StoreProvider></I18nProvider>;
}
