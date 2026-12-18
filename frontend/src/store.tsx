import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { ApiError, get, type ApiErrorBody, type AppState } from "./api";

export const PAGES = ["overview", "connection", "conversations", "analysis", "cleanup", "logs", "settings"] as const;
export type Page = (typeof PAGES)[number];
export type Notice = { tone: "error"; error: ApiErrorBody } | { tone: "ok"; key: string };

interface Store {
  state: AppState | null;
  offline: boolean;
  page: Page;
  go: (p: Page) => void;
  notice: Notice | null;
  setNotice: (n: Notice | null) => void;
  /** Run a request, refresh the state, and show any error. Resolves to undefined on failure. */
  run: <T>(action: () => Promise<T>) => Promise<T | undefined>;
}
const Context = createContext<Store | null>(null);

const readPage = (): Page => {
  const p = location.hash.slice(1) as Page;
  return PAGES.includes(p) ? p : "overview";
};

export function StoreProvider({ children }: { children: ReactNode }) {
  const [state, setState] = useState<AppState | null>(null);
  const [offline, setOffline] = useState(false);
  const [page, setPage] = useState<Page>(readPage);
  const [notice, setNotice] = useState<Notice | null>(null);
  const reported = useRef<string | null>(null);

  const refresh = useCallback(async () => {
    try {
      const s = await get<AppState>("/state");
      setState(s);
      setOffline(false);
      // A failed job is announced once, wherever the user happens to be.
      const id = s.job && `${s.job.kind}${s.job.started_at}`;
      if (s.job?.status === "failed" && s.job.error && reported.current !== id) {
        reported.current = id;
        setNotice({ tone: "error", error: s.job.error });
      }
    } catch (e) {
      if (!(e instanceof ApiError)) setOffline(true);
    }
  }, []);

  useEffect(() => {
    let live = true;
    let timer = 0;
    const loop = async () => {
      await refresh();
      if (live) timer = window.setTimeout(loop, 900);
    };
    void loop();
    const onHash = () => setPage(readPage());
    window.addEventListener("hashchange", onHash);
    return () => {
      live = false;
      clearTimeout(timer);
      window.removeEventListener("hashchange", onHash);
    };
  }, [refresh]);

  const run = useCallback(async <T,>(action: () => Promise<T>) => {
    setNotice(null);
    try {
      const value = await action();
      await refresh();
      return value;
    } catch (e) {
      if (e instanceof ApiError) setNotice({ tone: "error", error: e.body });
      else setOffline(true);
      return undefined;
    }
  }, [refresh]);

  const go = useCallback((p: Page) => {
    location.hash = p;
  }, []);

  return <Context.Provider value={{ state, offline, page, go, notice, setNotice, run }}>{children}</Context.Provider>;
}

export function useStore(): Store {
  const v = useContext(Context);
  if (!v) throw new Error("StoreProvider is missing");
  return v;
}
