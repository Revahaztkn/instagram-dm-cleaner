// Jumps of any size over repetitive chats: a merge must be right or admit a gap, never silently wrong.
import { readFileSync } from "node:fs";
globalThis.window = globalThis;
(0, eval)(readFileSync(new URL("../extension/core.js", import.meta.url), "utf8"));
const { prependOlder, removalVerdict } = window.__idcCore;
let seed = 1, gaps = 0, merges = 0;
const rnd = (n) => (seed = (seed * 48271) % 2147483647) % n;
for (let run = 0; run < 3000; run++) {
  const abc = run % 2 ? "aaaabbc" : "aabcdefgh", truth = Array.from({ length: 120 }, () => abc[rnd(abc.length)]);
  const row = (i, base) => ({ uid: base + i, fp: truth[i] });
  const known = Array.from({ length: 20 }, (_, i) => row(100 + i, 0));
  for (let look = 1; look < 12; look++) {
    const start = rnd(101), base = rnd(3) ? look * 1000 : 0;
    prependOlder(known, Array.from({ length: 20 }, (_, i) => row(start + i, base))) === null ? gaps++ : merges++;
    if (known.map((k) => k.fp).join("") !== truth.slice(120 - known.length).join("")) throw new Error(`wrong merge in run ${run}`);
  }
}
const ok = [0, 1, 2, 3, 4].map((uid) => ({ uid, fp: "ok" }));
const check = (i, after, want) => { const got = removalVerdict(ok, i, after); if (got !== want) throw new Error(`${got} != ${want}`); };
check(2, ok, "present"); check(2, ok.filter((m) => m.uid !== 2), "gone"); check(2, [], "unknown"); check(2, ok.slice(0, 2), "unknown");
check(2, [ok[0], ok[1], { uid: 9, fp: "ok" }, ok[3], ok[4]], "present"); check(4, [...ok.slice(0, 4), { uid: 9, fp: "ok" }], "present");
console.log(`ok: ${merges} merges, ${gaps} admitted gaps`);
