import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import en from "./en.json";
import tr from "./tr.json";

export type Lang = "tr" | "en";
type Params = Record<string, unknown>;
const tables: Record<Lang, Record<string, Record<string, string>>> = { tr, en };
const KEY = "idc.language";

function initial(): Lang {
  try {
    return localStorage.getItem(KEY) === "en" ? "en" : "tr"; // Turkish on first launch
  } catch {
    return "tr";
  }
}

export function translate(lang: Lang, key: string, params: Params = {}): string {
  const [group, name] = key.split(".");
  const text = tables[lang][group]?.[name];
  if (text === undefined) return key;
  const locale = lang === "tr" ? "tr-TR" : "en-GB";
  return text.replace(/\{(\w+)\}/g, (_, k: string) => {
    const v = params[k];
    return typeof v === "number" ? v.toLocaleString(locale) : String(v ?? "");
  });
}

interface I18n {
  lang: Lang;
  setLang: (l: Lang) => void;
  t: (key: string, params?: Params) => string;
  num: (n: number) => string;
  date: (iso: string | null | undefined) => string;
}
const Context = createContext<I18n | null>(null);

export function I18nProvider({ children, onChange }: { children: ReactNode; onChange?: (l: Lang) => void }) {
  const [lang, set] = useState<Lang>(initial);
  useEffect(() => {
    document.documentElement.lang = lang;
  }, [lang]);
  const setLang = useCallback((l: Lang) => {
    set(l);
    try {
      localStorage.setItem(KEY, l);
    } catch {
      /* private mode: the choice lasts for this visit */
    }
    onChange?.(l);
  }, [onChange]);
  const value = useMemo<I18n>(() => {
    const locale = lang === "tr" ? "tr-TR" : "en-GB";
    return {
      lang, setLang,
      t: (key, params) => translate(lang, key, params),
      num: (n) => n.toLocaleString(locale),
      date: (iso) => (iso ? new Date(iso).toLocaleString(locale, { dateStyle: "medium", timeStyle: "short" }) : ""),
    };
  }, [lang, setLang]);
  return <Context.Provider value={value}>{children}</Context.Provider>;
}

export function useI18n(): I18n {
  const v = useContext(Context);
  if (!v) throw new Error("I18nProvider is missing");
  return v;
}
