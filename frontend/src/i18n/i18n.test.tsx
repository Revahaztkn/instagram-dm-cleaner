import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { App } from "../App";
import en from "./en.json";
import tr from "./tr.json";
import { translate } from "./index";

const flat = (t: Record<string, Record<string, string>>) =>
  Object.entries(t).flatMap(([g, v]) => Object.entries(v).map(([k, s]) => [`${g}.${k}`, s] as const));
const params = (s: string) => [...s.matchAll(/\{(\w+)\}/g)].map((m) => m[1]).sort();
const sources = import.meta.glob("../*.tsx", { query: "?raw", import: "default", eager: true }) as Record<string, string>;

beforeEach(() => {
  localStorage.clear();
  location.hash = "";
  vi.stubGlobal("fetch", vi.fn(async (url: string) => ({
    ok: true,
    json: async () => (url.includes("/state")
      ? { demo: true, account: "disconnected", username: null, conversation: null, job: null, analysis: null } : []),
  })));
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

test("both languages have the same keys and placeholders, none empty", () => {
  const a = new Map(flat(tr)), b = new Map(flat(en));
  expect([...a.keys()].sort()).toEqual([...b.keys()].sort());
  for (const [k, s] of a) {
    expect(s.trim(), k).not.toBe("");
    expect(params(s), k).toEqual(params(b.get(k)!));
  }
});

test("every key used in the code exists", () => {
  const known = new Set<string>(flat(tr).map(([k]) => k));
  const groups = Object.keys(tr).join("|");
  for (const [file, text] of Object.entries(sources))
    for (const m of text.matchAll(new RegExp(`"((?:${groups})\\.\\w+)"`, "g"))) expect(known.has(m[1]), `${file}: ${m[1]}`).toBe(true);
});

test("inserts values", () => {
  expect(translate("tr", "errors.too_many_failures", { count: 3 })).toContain("3");
  expect(translate("en", "missing.key")).toBe("missing.key");
});

test("starts in Turkish, switches without reload, and remembers", async () => {
  render(<App />);
  await screen.findByRole("heading", { name: tr.overview.none_title });
  expect(document.documentElement.lang).toBe("tr");
  fireEvent.click(screen.getByRole("button", { name: "EN" }));
  await screen.findByRole("heading", { name: en.overview.none_title });
  expect(screen.queryByText(tr.nav.settings)).toBeNull();
  expect(document.documentElement.lang).toBe("en");
  cleanup();
  render(<App />);
  await screen.findByRole("heading", { name: en.overview.none_title });
});
