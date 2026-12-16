/* MiniMax H3 Studio — regressioni bootstrap UI (Step 111).
   Verifica che l'app non appaia mai vuota: l'overlay di avvio e' nel markup,
   copre l'app finche' i dati non sono pronti e i caricamenti partono in parallelo. */
"use strict";

const fs = require("fs");
const path = require("path");
const vm = require("vm");

const ROOT = path.join(__dirname, "..");
const html = fs.readFileSync(path.join(ROOT, "app", "ui", "index.html"), "utf8");
const i18n = JSON.parse(fs.readFileSync(path.join(ROOT, "app", "ui", "static", "i18n.json"), "utf8"));
const css = fs.readFileSync(path.join(ROOT, "app", "ui", "static", "design-system.css"), "utf8");

let passed = 0;
let failed = 0;
function check(label, cond) {
  if (cond) { passed++; console.log("[PASS]", label); }
  else { failed++; console.log("[FAIL]", label); }
}
function i18nGet(obj, dotted) {
  return dotted.split(".").reduce((acc, k) => (acc && typeof acc === "object" ? acc[k] : undefined), obj);
}

// 1. L'overlay di avvio e' nel markup, prima dell'app.
const overlayPos = html.indexOf('id="boot-overlay"');
check("1.1 overlay #boot-overlay presente nel markup", overlayPos >= 0);
check("1.2 l'overlay precede .app-shell (e' il primo elemento visibile)", overlayPos > html.indexOf("<body>") && overlayPos < html.indexOf('<div class="app-shell">'));
check("1.3 l'overlay ha logo, titolo, versione, barra e stato", ['class="boot-logo"', 'class="boot-title"', 'id="boot-ver"', 'id="boot-bar"', 'id="boot-fill"', 'id="boot-status"'].every((m) => html.indexOf(m) >= 0));
check("1.4 l'overlay usa l'icona ufficiale dell'app", html.indexOf('class="boot-logo" src="/static/icon.svg"') >= 0);
check("1.5 la barra di avanzamento e' accessibile (progressbar + aria)", html.indexOf('role="progressbar"') >= 0 && html.indexOf('aria-valuenow="0"') >= 0 && html.indexOf('aria-valuemax="100"') >= 0);
check("1.6 l'overlay annuncia lo stato (role=status, aria-live)", html.indexOf('role="status" aria-live="polite"') >= 0);
check("1.7 area di errore prevista ma nascosta di default", html.indexOf('id="boot-error" role="alert"') >= 0 && html.indexOf(".boot-error{margin-top:12px;") >= 0 && html.indexOf("display:none}") >= 0);

// 2. Stile allineato al design system: nessun colore/font hardcoded nel blocco boot.
const bootCssStart = html.indexOf("#boot-overlay{");
const bootCssEnd = html.indexOf("</style>", bootCssStart);
const bootCss = html.slice(bootCssStart, bootCssEnd);
check("2.1 il blocco boot usa i token del design system", ["var(--bg-canvas)", "var(--bg-surface-1)", "var(--bg-surface-3)", "var(--border-default)", "var(--text-primary)", "var(--text-secondary)", "var(--text-muted)", "var(--accent-grad)", "var(--radius-lg)", "var(--shadow-card)", "var(--font-sans)", "var(--font-mono)"].every((t) => bootCss.indexOf(t) >= 0));
check("2.2 la tipografia segue la scala dell'app", ["var(--fs-xl)", "var(--fs-sm)", "var(--fs-2xs)"].every((t) => bootCss.indexOf(t) >= 0));
check("2.3 nessun colore esadecimale hardcoded nel blocco boot", !/#[0-9a-fA-F]{3,8}\b/.test(bootCss));
check("2.4 nessuna famiglia mono hardcoded (convenzione Step 106)", !/font-family:(?!\s*var\(--font-mono\))[^;"}]*mono/i.test(bootCss));
check("2.5 l'overlay sta sopra l'app (z-index elevato) e a schermo intero", bootCss.indexOf("position:fixed;inset:0") >= 0 && /z-index:99\d\d/.test(bootCss));
check("2.6 la chiusura e' una dissolvenza, non un salto", bootCss.indexOf("transition:opacity .28s ease,visibility .28s ease") >= 0 && bootCss.indexOf("#boot-overlay[hidden]{display:flex;opacity:0;visibility:hidden") >= 0);
check("2.7 rispetta prefers-reduced-motion", bootCss.indexOf("@media (prefers-reduced-motion: reduce)") >= 0);

// 3. init(): caricamenti in parallelo e overlay chiuso solo a dati pronti.
const initSrc = html.slice(html.indexOf("async function init(){"), html.indexOf("if(document.readyState==='loading')"));
check("3.1 i caricamenti partono in parallelo con Promise.all", initSrc.indexOf("await Promise.all([") >= 0);
["loadConfig", "loadPromptLibrary", "loadAssets", "pollStatus", "loadQueue", "loadHistory", "loadProjects", "loadLibrary", "loadTasksUI"].forEach((fn, i) => {
  check(`3.${i + 2} ${fn} avviato tramite bootStep()`, initSrc.indexOf(`bootStep(${fn})`) >= 0);
});
const oldSerial = /await loadConfig\(\);\s*\n\s*await loadPromptLibrary\(\);/.test(initSrc);
check("3.11 la sequenza seriale precedente non esiste piu", !oldSerial);
check("3.12 ogni caricamento incrementa l'avanzamento", html.indexOf("function bootStep(fn){") >= 0 && html.indexOf(".then(bootTick);") >= 0);
check("3.13 un errore in un caricamento non blocca gli altri", html.indexOf("return Promise.resolve().then(fn).catch(function(e){ console.error('boot step',e); }).then(bootTick);") >= 0);
// I line ending del repo sono CRLF: normalizzo prima del confronto.
const initNorm = initSrc.replace(/\r\n/g, "\n");
check("3.14 l'overlay si chiude solo alla fine di init()", initNorm.trim().endsWith("bootDone();\n}"));
check("3.15 gli errori di init() sono gestiti da bootFail()", html.indexOf("init().catch(bootFail)") >= 0);
check("3.16 bootFail() non lascia l'app bloccata dietro l'overlay", html.indexOf("setTimeout(bootDone,2500);") >= 0);

// 4. Il totale dei passi combacia con i caricamenti effettivi.
const totalMatch = html.match(/var BOOT_TOTAL=(\d+), BOOT_DONE=0;/);
check("4.1 BOOT_TOTAL e' dichiarato", !!totalMatch);
const bootCalls = (initSrc.match(/bootStep\(/g) || []).length;
check("4.2 BOOT_TOTAL copre tutti i bootStep (i18n incluso)", !!totalMatch && parseInt(totalMatch[1], 10) === bootCalls);

// 5. Chiavi i18n complete.
["boot.loading", "boot.ready", "boot.failed"].forEach((key, i) => {
  const entry = i18nGet(i18n, key);
  check(`5.${i + 1} i18n ${key} completo IT/EN`, !!entry && typeof entry.it === "string" && entry.it.length > 0 && typeof entry.en === "string" && entry.en.length > 0);
});

// 6. Comportamento reale: avanzamento della barra e chiusura dell'overlay.
function makeEl(id) {
  return {
    id: id || "", innerHTML: "", textContent: "", value: "", hidden: false, disabled: false,
    dataset: {}, style: { cssText: "", setProperty() {} }, attrs: {}, children: [],
    classList: { _s: new Set(), toggle() {}, add(c) { this._s.add(c); }, remove() {}, contains(c) { return this._s.has(c); } },
    setAttribute(k, v) { this.attrs[k] = String(v); }, getAttribute(k) { return this.attrs[k] ?? null; },
    removeAttribute() {}, querySelector() { return null; }, querySelectorAll() { return []; },
    appendChild(c) { return c; }, addEventListener() {}, removeEventListener() {},
    focus() {}, click() {}, closest() { return null; }, scrollIntoView() {}, select() {},
    getContext() { return new Proxy({}, { get: () => () => undefined, set: () => true }); },
    files: [], checked: false, href: "", src: "", scrollTop: 0, scrollHeight: 0, offsetHeight: 100,
    parentNode: { removeChild() { this.removed = true; } },
  };
}
const elements = new Map();
const documentMock = {
  readyState: "complete", body: makeEl("body"), documentElement: makeEl("html"), head: makeEl("head"),
  getElementById(id) { if (!elements.has(id)) elements.set(id, makeEl(id)); return elements.get(id); },
  createElement() { return makeEl(""); }, createTextNode(t) { return { text: t }; },
  querySelector() { return null; }, querySelectorAll() { return []; }, addEventListener() {},
};
const sandbox = {
  console: { log() {}, warn() {}, error() {}, info() {} },
  document: documentMock,
  navigator: { userAgent: "node", clipboard: { writeText: async () => {} } },
  location: { protocol: "http:", host: "localhost:8000", search: "", href: "http://localhost:8000/" },
  history: { pushState() {}, replaceState() {} },
  localStorage: { _d: {}, getItem(k) { return this._d[k] ?? null; }, setItem(k, v) { this._d[k] = String(v); }, removeItem(k) { delete this._d[k]; } },
  fetch: async () => ({ ok: false, status: 404, json: async () => ({}), blob: async () => ({}) }),
  WebSocket: class { constructor() { this.onmessage = null; this.onclose = null; } close() {} send() {} },
  setInterval: () => 0, clearInterval: () => {}, setTimeout: () => 0, clearTimeout: () => {},
  requestAnimationFrame: () => 0, getComputedStyle: () => ({ getPropertyValue: () => "#000" }),
  confirm: () => true, alert: () => {},
  URLSearchParams, Blob, FileReader: class { readAsDataURL() {} },
  JSON, Math, Date, Object, Array, Number, String, parseInt, parseFloat, isNaN, encodeURIComponent, decodeURIComponent,
};
sandbox.window = sandbox;
sandbox.globalThis = sandbox;
vm.createContext(sandbox);

const scriptStart = html.indexOf("<script>", html.indexOf("<body>"));
const scriptEnd = html.indexOf("</script>", scriptStart);
let script = html.slice(scriptStart + 8, scriptEnd);
const tail = script.lastIndexOf("})();");
script = script.slice(0, tail) + `window.__boot={bootTick:bootTick,bootDone:bootDone,bootFail:bootFail,bootStep:bootStep};` + "\n" + script.slice(tail);
vm.runInContext(script, sandbox, { filename: "inline-app.js" });
const B = sandbox.__boot;

check("6.1 le funzioni di bootstrap sono definite", !!B && typeof B.bootTick === "function" && typeof B.bootDone === "function" && typeof B.bootFail === "function");

const fill = documentMock.getElementById("boot-fill");
const status = documentMock.getElementById("boot-status");
const bar = documentMock.getElementById("boot-bar");
const overlay = documentMock.getElementById("boot-overlay");

B.bootTick();
B.bootTick();
check("6.2 bootTick aggiorna la barra di avanzamento", fill.style.width === "20%");
check("6.3 bootTick aggiorna il valore accessibile della progressbar", bar.getAttribute("aria-valuenow") === "20");
check("6.4 bootTick mostra il contatore dei dati caricati", /2\/10$/.test(status.textContent));
check("6.5 l'overlay e' ancora visibile durante il caricamento", overlay.hidden === false);

// Un caricamento lento/fallito non deve interrompere gli altri.
let slowDone = false;
const failing = B.bootStep(() => { throw new Error("rete giu"); });
const slow = B.bootStep(() => new Promise((res) => { slowDone = true; res(); }));
Promise.all([failing, slow]).then(() => {
  check("6.6 un caricamento fallito non blocca gli altri", slowDone === true);
  check("6.7 l'avanzamento conta anche i caricamenti falliti", /4\/10$/.test(status.textContent));

  B.bootDone();
  check("6.8 bootDone segna il caricamento come pronto", /Pronto|Ready|boot\.ready/.test(status.textContent));
  check("6.9 bootDone porta la barra al 100%", fill.style.width === "100%");
  check("6.10 bootDone nasconde l'overlay (fade-out CSS)", overlay.hidden === true);

  B.bootFail(new Error("boom"));
  check("6.11 bootFail mostra il messaggio di errore", overlay.classList.contains("is-error") && documentMock.getElementById("boot-error").textContent.length > 0);

  console.log("RISULTATO:", passed, "PASS,", failed, "FAIL");
  process.exit(failed ? 1 : 0);
});
