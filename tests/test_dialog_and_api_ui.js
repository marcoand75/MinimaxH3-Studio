// Regressioni per il dialog di naming del progetto (#name-modal).
// Il box per il nome esisteva solo nello Studio: dal Storico o dai Progetti
// l'utente riceveva un avviso ma non aveva modo di completare il salvataggio.
const fs = require("fs");
const vm = require("vm");
const path = require("path");

const html = fs.readFileSync(path.join(__dirname, "..", "app", "ui", "index.html"), "utf8");

let passed = 0;
let failed = 0;
function check(name, cond) {
  if (cond) { passed++; console.log("[PASS]", name); }
  else { failed++; console.log("[FAIL]", name); }
}

// --- Estrazione del codice reale dal markup ---------------------------------
const declStart = html.indexOf("var h3NamePending=null;");
const fnStart = html.indexOf("function h3AskProjectName(){");
check("36.1 h3AskProjectName e' definito nel markup", declStart >= 0 && fnStart >= 0);
if (declStart < 0 || fnStart < 0) {
  console.log("RISULTATO:", passed, "PASS,", failed, "FAIL");
  process.exit(1);
}
const fnEnd = html.indexOf("\n}", html.indexOf("return h3NamePending;", fnStart)) + 2;
const code = html.slice(declStart, fnEnd);

// --- DOM minimale ------------------------------------------------------------
function mkEl(id) {
  return {
    id, hidden: true, value: "", _handlers: {},
    set onclick(v) { this._handlers.click = v; },
    get onclick() { return this._handlers.click; },
    set onkeydown(v) { this._handlers.keydown = v; },
    get onkeydown() { return this._handlers.keydown; },
    focus() { this.focused = true; },
    select() { this.selected = true; },
  };
}

const els = {};
["name-modal", "name-modal-input", "name-modal-confirm", "name-modal-cancel", "name-modal-x"]
  .forEach((id) => { els[id] = mkEl(id); });

const notices = [];
const sandbox = {
  document: { getElementById: (id) => els[id] || null },
  state: { currentProject: null },
  notify: (m) => notices.push(m),
  t: (k) => k,
  Promise,
  setTimeout: () => 0,
  console,
};
vm.createContext(sandbox);
vm.runInContext(code + "\nthis.ask=h3AskProjectName;", sandbox);

async function run() {
  // 1) chiede e risolve con il nome
  const p = sandbox.ask();
  check("36.2 il dialog si apre", els["name-modal"].hidden === false);
  check("36.3 il campo parte vuoto senza progetto corrente", els["name-modal-input"].value === "");
  els["name-modal-input"].value = "  Progetto Test  ";
  els["name-modal-confirm"].onclick();
  const r = await p;
  check("36.4 il nome viene trimmato", r === "Progetto Test");
  check("36.5 il dialog si chiude dopo la conferma", els["name-modal"].hidden === true);

  // 2) annulla -> null
  const p2 = sandbox.ask();
  els["name-modal-cancel"].onclick();
  check("36.6 l'annullamento restituisce null", (await p2) === null);

  // 3) nome vuoto -> il dialog resta aperto e notifica
  const p3 = sandbox.ask();
  els["name-modal-input"].value = "   ";
  els["name-modal-confirm"].onclick();
  check("36.7 con nome vuoto il dialog resta aperto", els["name-modal"].hidden === false);
  check("36.8 con nome vuoto viene notificato il motivo", notices.indexOf("projects.name_required") >= 0);
  els["name-modal-cancel"].onclick();
  await p3;

  // 4) precompila il nome corrente
  sandbox.state.currentProject = { name: "Esistente" };
  const p4 = sandbox.ask();
  check("36.9 precompila il nome del progetto corrente", els["name-modal-input"].value === "Esistente");
  els["name-modal-cancel"].onclick();
  await p4;

  // 5) richieste concorrenti condividono la stessa promise
  const p5 = sandbox.ask();
  const p6 = sandbox.ask();
  els["name-modal-input"].value = "Unico";
  els["name-modal-confirm"].onclick();
  check("36.10 le richieste concorrenti condividono la stessa promise", (await p5) === "Unico" && (await p6) === "Unico");

  // 6) Enter conferma
  const p7 = sandbox.ask();
  els["name-modal-input"].value = "Da Invio";
  els["name-modal-input"].onkeydown({ key: "Enter", preventDefault() {} });
  check("36.11 Enter conferma il nome", (await p7) === "Da Invio");

  // 7) backdrop chiude con null
  const p8 = sandbox.ask();
  els["name-modal"].onclick({ target: els["name-modal"] });
  check("36.12 il click sul backdrop chiude con null", (await p8) === null);

  // 8) la X chiude con null
  const p9 = sandbox.ask();
  els["name-modal-x"].onclick();
  check("36.13 la X chiude con null", (await p9) === null);

  // --- api(): il body della risposta e' monouso --------------------------------
  //     json()/text() e blob() non possono essere letti insieme: altrimenti
  //     fetch solleva "Body has already been consumed" e l'export .zip fallisce.
  const apiStart = html.indexOf("async function api(path,opts){");
  const apiEnd = html.indexOf("\n}", html.indexOf("blob:function(){ return readBlob(); }", apiStart)) + 2;
  const apiCode = html.slice(apiStart, apiEnd);
  check("36.14 api() e' definito nel markup", apiStart >= 0 && apiEnd > apiStart);

  let textCalls = 0;
  let blobCalls = 0;
  const apiSandbox = {
    Object, Promise, console,
    state: { config: { network: { api_key: "" } } },
    apiHeaders: () => ({}),
    fetch: async () => ({
      ok: true,
      status: 200,
      headers: {},
      text: async () => { textCalls++; return '{"ok":1}'; },
      blob: async () => { blobCalls++; return { size: 42 }; },
    }),
  };
  vm.createContext(apiSandbox);
  vm.runInContext(apiCode + "\nthis.api=api;", apiSandbox);

  const resp = await apiSandbox.api("/x");
  const parsed = await resp.json();
  check("36.15 json() restituisce il body parsato", parsed && parsed.ok === 1);
  const blob = await resp.blob();
  check("36.16 blob() funziona dopo json() senza consumare il body due volte", blob && blob.size === 42 && textCalls === 1 && blobCalls === 1);

  const resp2 = await apiSandbox.api("/y");
  const text = await resp2.text();
  check("36.17 text() restituisce il body grezzo", text === '{"ok":1}');
  const blob2 = await resp2.blob();
  check("36.18 blob() funziona dopo text()", blob2 && blob2.size === 42);

  console.log("RISULTATO:", passed, "PASS,", failed, "FAIL");
  process.exit(failed ? 1 : 0);
}

run().catch((e) => { console.error("ERRORE:", e.message); process.exit(1); });
