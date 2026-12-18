window.__idcStyle = `
:host { color-scheme: dark; }
* { box-sizing: border-box; margin: 0; }
.panel, .tab { font: 14px/1.45 "Segoe UI Variable Text", "Segoe UI", system-ui, sans-serif; font-variant-numeric: tabular-nums; color: #e9e6df; }
.panel { position: fixed; top: 12px; right: 12px; width: 352px; max-height: calc(100vh - 24px); overflow-y: auto; background: #111c30; border: 1px solid #33415d; border-radius: 12px; padding: 16px 20px 18px; display: grid; gap: 16px; box-shadow: 0 12px 40px rgb(0 0 0 / .45); }
.tab { position: fixed; right: 0; top: 40%; background: #cba65f; color: #17191e; font-weight: 600; border: 0; border-radius: 8px 0 0 8px; padding: 12px 8px; writing-mode: vertical-rl; cursor: pointer; }
header, .row { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }
h1 { font-size: 16px; font-weight: 600; margin-right: auto; }
h2 { font-size: 16px; font-weight: 600; line-height: 1.3; }
h2 small { font-weight: 400; color: #a3aec2; margin-left: 8px; font-size: 13px; }
section { display: grid; gap: 12px; }
.soft { color: #a3aec2; } .warn { color: #dcbb7c; } .error { color: #f5c9bd; background: #3a211d; padding: 10px 12px; border-radius: 6px; }
.job { border-bottom: 1px solid #2d3a53; padding: 14px 0; margin: -14px 0 0; gap: 8px; position: sticky; top: -17px; z-index: 1; background: #111c30; }
button, input { font: inherit; color: inherit; }
button { background: #1b2942; border: 1px solid #3c4b69; border-radius: 6px; padding: 7px 13px; cursor: pointer; }
button:hover:not(:disabled) { border-color: #a3aec2; }
button:disabled, fieldset:disabled { opacity: .5; cursor: not-allowed; }
fieldset:disabled button, fieldset:disabled input { opacity: 1; }
button.primary { background: #cba65f; border-color: #cba65f; color: #17191e; font-weight: 600; }
button.danger { background: #a8432d; border-color: #a8432d; color: #fff; font-weight: 600; }
button.quiet { background: none; border-color: transparent; color: #a3aec2; }
:focus-visible { outline: 2px solid #dcbb7c; outline-offset: 2px; }
.langs { display: flex; border: 1px solid #33415d; border-radius: 6px; overflow: hidden; }
.langs button { border: 0; border-radius: 0; background: none; padding: 3px 9px; color: #a3aec2; }
.langs button[aria-pressed=true] { background: #263654; color: #dcbb7c; font-weight: 600; }
svg { width: 100%; height: 64px; border-block: 1px solid #2d3a53; }
.theirs { fill: #64748f; } .mine { fill: #cba65f; } .gone { fill: #37445c; } .bad { fill: #d9785f; }
dl { display: grid; grid-template-columns: repeat(4, auto); gap: 8px; justify-content: space-between; }
dt { color: #a3aec2; font-size: 12.5px; } dd { font-size: 19px; font-weight: 600; }
fieldset { border: 0; padding: 0; min-width: 0; } legend { font-weight: 600; padding: 0 0 6px; }
.types { display: grid; grid-template-columns: 1fr 1fr; gap: 0 18px; }
.types label { display: flex; gap: 8px; align-items: center; padding: 4px 0; } .types b { margin-left: auto; } .off { color: #8793aa; }
.mode { display: flex; gap: 10px; align-items: start; padding: 5px 0; color: #a3aec2; } .mode b { display: block; color: #e9e6df; } .mode input { margin-top: 4px; }
input[type=checkbox], input[type=radio] { accent-color: #cba65f; flex: none; }
input:not([type=checkbox]):not([type=radio]) { background: #17191e; border: 1px solid #4a5a7a; border-radius: 6px; padding: 6px 10px; width: 100%; }
.ask { background: #1b2942; border: 1px solid #a8432d; border-radius: 8px; padding: 14px; display: grid; gap: 10px; }
details { border-top: 1px solid #2d3a53; padding-top: 12px; } summary { cursor: pointer; font-weight: 600; }
details label { display: grid; gap: 5px; margin-top: 10px; } details p { margin-top: 8px; }
ul { list-style: none; padding: 0; margin-top: 8px; max-height: 220px; overflow-y: auto; }
li { display: grid; grid-template-columns: auto 1fr; gap: 10px; padding: 5px 0; border-bottom: 1px solid #22304a; font-size: 13px; }
time { color: #a3aec2; } li.error { background: none; padding: 5px 0; } li.success span { color: #86bd9d; } li.warning span { color: #dcbb7c; } li.error span { color: #e58a73; }
progress { width: 100%; height: 6px; appearance: none; border: 0; } progress::-webkit-progress-bar { background: #2d3a53; border-radius: 3px; } progress::-webkit-progress-value { background: #cba65f; border-radius: 3px; }
`;
