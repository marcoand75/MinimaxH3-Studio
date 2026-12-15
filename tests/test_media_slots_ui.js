/* Test di regressione headless per lo Step 2 (Immagini di riferimento):
   riproduce il flusso "nuovo progetto" (nessun progetto caricato) con un mock DOM
   minimo ed esegue davvero renderStepPanels/renderMediaSlots per ogni tier.
   Copre: selezione tier -> avanzamento -> slot vuoti renderizzati -> slot pieno
   con anteprima -> risorsa di libreria con piu foto (frecce e contatore). */
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const ROOT = path.join(__dirname, "..");
const html = fs.readFileSync(path.join(ROOT, "app", "ui", "index.html"), "utf8");
const libData = JSON.parse(fs.readFileSync(path.join(ROOT, "app", "data", "prompt_library.json"), "utf8"));

const scriptStart = html.indexOf("<script>", html.indexOf("<body>"));
const scriptEnd = html.indexOf("</script>", scriptStart);
if (scriptStart < 0 || scriptEnd < 0) {
  console.error("BLOCCO JS APP NON TROVATO");
  process.exit(1);
}
let script = html.slice(scriptStart + 8, scriptEnd);
const expose = `window.__h3x={state:state,h3ApplyTierDefinition:h3ApplyTierDefinition,renderStepPanels:renderStepPanels,renderStepper:renderStepper,renderTierGrid:renderTierGrid,renderMediaSlots:renderMediaSlots,h3TierDef:h3TierDef,mediaSlotsComplete:mediaSlotsComplete,h3DialogueReady:h3DialogueReady};`;
const tail = script.lastIndexOf("})();");
if (tail < 0) {
  console.error("CHIUSURA IIFE NON TROVATA");
  process.exit(1);
}
script = script.slice(0, tail) + expose + "\n" + script.slice(tail);

let passed = 0;
let failed = 0;
function check(name, cond) {
  if (cond) { passed++; console.log("[PASS]", name); }
  else { failed++; console.log("[FAIL]", name); }
}

function makeEl(id) {
  const el = {
    id: id || "", innerHTML: "", textContent: "", value: "", hidden: false, disabled: false,
    dataset: {}, style: { cssText: "", setProperty() {} }, attrs: {}, children: [],
    classList: {
      _s: new Set(),
      toggle(c, f) { if (f === undefined) f = !this._s.has(c); if (f) this._s.add(c); else this._s.delete(c); return f; },
      add(...c) { c.forEach((x) => this._s.add(x)); },
      remove(...c) { c.forEach((x) => this._s.delete(x)); },
      contains(c) { return this._s.has(c); },
    },
    setAttribute(k, v) { this.attrs[k] = String(v); },
    getAttribute(k) { return this.attrs[k] !== undefined ? this.attrs[k] : null; },
    removeAttribute(k) { delete this.attrs[k]; },
    querySelector() { return null; },
    querySelectorAll() { return []; },
    appendChild(c) { this.children.push(c); return c; },
    addEventListener() {}, removeEventListener() {},
    focus() {}, click() {}, closest() { return null; }, scrollIntoView() {}, select() {},
    getContext() { return new Proxy({}, { get: () => () => undefined, set: () => true }); },
    files: [], checked: false, href: "", src: "", scrollTop: 0, scrollHeight: 0, offsetHeight: 100,
  };
  return el;
}

const elements = new Map();
const documentMock = {
  readyState: "complete",
  body: makeEl("body"),
  documentElement: makeEl("html"),
  head: makeEl("head"),
  getElementById(id) {
    if (!elements.has(id)) elements.set(id, makeEl(id));
    return elements.get(id);
  },
  createElement() { return makeEl(""); },
  createTextNode(t) { return { text: t }; },
  querySelector() { return null; },
  querySelectorAll() { return []; },
  addEventListener() {},
};

const sandbox = {
  console: { log() {}, warn() {}, error() {}, info() {} },
  document: documentMock,
  navigator: { userAgent: "node", clipboard: { writeText: async () => {} } },
  location: { protocol: "http:", host: "localhost:8000", search: "", href: "http://localhost:8000/" },
  history: { pushState() {}, replaceState() {} },
  localStorage: {
    _d: {},
    getItem(k) { return this._d[k] !== undefined ? this._d[k] : null; },
    setItem(k, v) { this._d[k] = String(v); },
    removeItem(k) { delete this._d[k]; },
  },
  fetch: async () => ({ ok: false, status: 404, json: async () => ({}), blob: async () => ({}) }),
  WebSocket: class { constructor() { this.onmessage = null; this.onclose = null; } close() {} send() {} },
  setInterval: () => 0, clearInterval: () => {}, setTimeout: () => 0, clearTimeout: () => {},
  requestAnimationFrame: () => 0,
  getComputedStyle: () => ({ getPropertyValue: () => "#000000" }),
  confirm: () => true, alert: () => {},
  URLSearchParams, Blob, FileReader: class { readAsDataURL() {} },
  JSON, Math, Date, Object, Array, Number, String, parseInt, parseFloat, isNaN, encodeURIComponent, decodeURIComponent,
};
sandbox.window = sandbox;
sandbox.globalThis = sandbox;
vm.createContext(sandbox);

try {
  vm.runInContext(script, sandbox, { filename: "inline-app.js" });
} catch (e) {
  console.error("ECCEZIONE AL CARICAMENTO DELL'APP:", e && e.stack ? e.stack.split("\n").slice(0, 4).join("\n") : e);
  process.exit(1);
}

const X = sandbox.__h3x;
if (!X) {
  console.error("ESPOSIZIONE DELLE FUNZIONI MANCANTE");
  process.exit(1);
}

if (libData.tiers && !libData.tiers.T5_talking_avatar) libData.tiers.T5_talking_avatar = sandbox.H3_DEFAULT_T5_TIER;
const tierKeys = Object.keys(libData.tiers || {});
check("1 libreria tier non vuota", tierKeys.length > 0);

function freshFlow(tierId) {
  X.state.tab = "studio"; X.state.step = 1; X.state.maxStep = 1;
  X.state.tier = null; X.state.openCats = {};
  X.state.refImages = []; X.state.extraSlots = 0;
  X.state.promptLibrary = libData;
  X.state.submitting = false;
  const slotsEl = documentMock.getElementById("media-slots");
  slotsEl.innerHTML = "";
  const errors = [];
  try {
    X.state.tier = tierId;
    X.h3ApplyTierDefinition(libData, tierId);
    X.state.maxStep = Math.max(X.state.maxStep, 2);
    X.renderStepper();
    X.renderTierGrid();
    X.renderStepPanels();
  } catch (e) { errors.push("selezione: " + (e && e.message)); }
  X.state.step = 2;
  X.state.maxStep = Math.max(X.state.maxStep, 2);
  X.renderStepper();
  try { X.renderStepPanels(); } catch (e) { errors.push("step2: " + (e && e.message)); }
  return { errors, slotsEl };
}

// 2. Nuovo progetto: per ogni tier lo step 2 renderizza gli slot senza eccezioni
const perTier = tierKeys.map((tk) => ({ tk, ...freshFlow(tk) }));
perTier.forEach((r) => {
  check(`2 nuovo progetto ${r.tk}: nessuna eccezione`, r.errors.length === 0);
});
check("3 nuovo progetto: gli slot vuoti mostrano il pulsante Aggiungi immagine", perTier.every((r) => r.slotsEl.innerHTML.indexOf("media-add") >= 0));
check("4 nuovo progetto: s2-next resta disabilitato senza immagini obbligatorie", perTier.every((r) => documentMock.getElementById("s2-next").disabled === true));

// 5. Con l'immagine obbligatoria caricata s2-next si abilita (tier a slot singolo)
const single = perTier.find((r) => r.tk === "T0_single_anchor") || perTier[0];
X.state.refImages[0] = { preview: "data:image/png;base64,AAA", data: "data:image/png;base64,AAA", name: "soggetto.png" };
single.slotsEl.innerHTML = "";
try { X.renderStepPanels(); } catch (e) { check("5 render con slot pieno senza eccezioni", false); }
check("5 render con slot pieno senza eccezioni", single.slotsEl.innerHTML.indexOf("media-thumb") >= 0);
check("6 con l'immagine obbligatoria s2-next si abilita", documentMock.getElementById("s2-next").disabled === false);

// 7. Risorsa di libreria con piu foto: frecce e contatore sull'anteprima
X.state.refImages[0].libImages = ["/a.png", "/b.png", "/c.png"];
X.state.refImages[0].libNames = ["a.png", "b.png", "c.png"];
X.state.refImages[0].libImageIdx = 0;
single.slotsEl.innerHTML = "";
try { X.renderMediaSlots(); } catch (e) { check("7 render navigazione foto senza eccezioni", false); }
const slotHtml = single.slotsEl.innerHTML;
check("7 render navigazione foto senza eccezioni", slotHtml.indexOf("media-thumb-wrap") >= 0);
check("8 freccia successiva e precedente presenti", slotHtml.indexOf('data-lib-nav="next"') >= 0 && slotHtml.indexOf('data-lib-nav="prev"') >= 0);
check("9 contatore foto presente (1/3)", slotHtml.indexOf("1/3") >= 0);

// 10. Risorsa con una sola foto: nessuna freccia
X.state.refImages[0].libImages = [];
X.state.refImages[0].libNames = [];
single.slotsEl.innerHTML = "";
try { X.renderMediaSlots(); } catch (e) { check("10 render foto singola senza eccezioni", false); }
check("10 render foto singola senza eccezioni", single.slotsEl.innerHTML.indexOf("media-thumb-wrap") < 0);

// 11. Slot extra vuoto (indice oltre le immagini) non rompe il render
X.state.refImages[1] = { preview: "data:image/png;base64,BBB", data: "data:image/png;base64,BBB", name: "scena.png" };
X.state.refImages[2] = undefined;
single.slotsEl.innerHTML = "";
let errHole = null;
try { X.renderMediaSlots(); } catch (e) { errHole = e; }
check("11 slot vuoto in mezzo non rompe il render", errHole === null && single.slotsEl.innerHTML.indexOf("media-add") >= 0);

console.log("RISULTATO:", passed, "PASS,", failed, "FAIL");
process.exit(failed ? 1 : 0);
