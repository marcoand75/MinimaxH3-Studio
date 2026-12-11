// Test: sequenza frame anteprima live (pushPreviewFrame / renderPreviewGallery / renderPreviewOptions)
const fs = require("fs");
const vm = require("vm");
const path = require("path");

const html = fs.readFileSync(path.join(__dirname, "..", "app", "ui", "index.html"), "utf8");
const start = html.indexOf("function h3PreviewCfg()");
const end = html.indexOf("function blocksTotal()");
if (start < 0 || end < 0) { console.error("Blocco preview non trovato"); process.exit(1); }
const block = html.slice(start, end);

let passed = 0, failed = 0;
function check(name, ok) { console.log((ok ? "[PASS] " : "[FAIL] ") + name); ok ? passed++ : failed++; }

function el() {
  return { hidden: false, textContent: "", innerHTML: "", dataset: {}, options: [], value: "", _attrs: {},
    getAttribute(k) { return this._attrs[k] || null; }, setAttribute(k, v) { this._attrs[k] = v; },
    set src(v) { this._attrs.src = v; }, get src() { return this._attrs.src; },
    querySelectorAll() { return []; } };
}
const dom = { "preview-wait": el(), "preview-img": el(), "preview-cap": el(), "preview-strip": el(), "f-preview-seq": el(), "f-preview-method": el() };
const ctx = {
  state: { config: { preview: { enabled: true, method: "taesd", sequence_limit: 4 } }, previewEnabled: true, previewFrames: [], previewSel: null, previewJobId: null, activeJob: { job_id: "J1", status: "running" } },
  LANG: "it",
  document: { getElementById: (id) => dom[id] || null },
  t: (k) => k,
  esc: (s) => String(s),
  api: async () => ({ ok: true, json: async () => ({}) }),
  console,
};
vm.createContext(ctx);
vm.runInContext(block, ctx);

// 1. limite sequenza rispettato (4) e job nuovo azzera i frame
for (let i = 1; i <= 6; i++) ctx.pushPreviewFrame({ job_id: "J1", image: "data:i" + i, step: i, total_steps: 6 });
check("1 sequenza limitata a sequence_limit=4", ctx.state.previewFrames.length === 4 && ctx.state.previewFrames[0].step === 3);
ctx.pushPreviewFrame({ job_id: "J2", image: "data:x", step: 1, total_steps: 6 });
check("2 nuovo job azzera la sequenza", ctx.state.previewFrames.length === 1 && ctx.state.previewJobId === "J2");

// 3. galleria: segue l'ultimo frame (LIVE) e mostra miniature
ctx.state.activeJob = { job_id: "J2", status: "running" };
for (let i = 2; i <= 3; i++) ctx.pushPreviewFrame({ job_id: "J2", image: "data:y" + i, step: i, total_steps: 6 });
const pv = el();
ctx.renderPreviewGallery(pv);
check("3 galleria visibile e immagine = ultimo frame", pv.hidden === false && dom["preview-img"].src === "data:y3");
check("4 didascalia indica LIVE", dom["preview-cap"].textContent.indexOf("LIVE") >= 0);
check("5 strip con miniature (3 frame)", (dom["preview-strip"].innerHTML.match(/preview-thumb/g) || []).length >= 3);

// 6. selezione manuale di un frame precedente: niente LIVE
ctx.state.previewSel = 0;
ctx.renderPreviewGallery(pv);
check("6 frame selezionato manualmente, senza LIVE", dom["preview-img"].src === "data:x" && dom["preview-cap"].textContent.indexOf("LIVE") < 0);

// 7. in attesa del primo frame (job running, nessun frame)
ctx.state.previewFrames = []; ctx.state.previewSel = null;
ctx.renderPreviewGallery(pv);
check("7 messaggio di attesa se nessun frame", pv.hidden === false && dom["preview-wait"].hidden === false && dom["preview-img"].hidden === true);

// 8. anteprima disattivata o job concluso senza frame: nascosta
ctx.state.previewEnabled = false;
ctx.renderPreviewGallery(pv);
check("8 anteprima nascosta se disattivata", pv.hidden === true);
ctx.state.previewEnabled = true; ctx.state.activeJob = { job_id: "J2", status: "completed" };
ctx.renderPreviewGallery(pv);
check("9 nascosta se job concluso e nessun frame", pv.hidden === true);

// 10. opzioni: valori letti dalla config
ctx.renderPreviewOptions();
check("10 select sequenza=4 e metodo=taesd da config", dom["f-preview-seq"].value === "4" && dom["f-preview-method"].value === "taesd");

console.log("RISULTATO:", passed, "PASS,", failed, "FAIL");
process.exit(failed ? 1 : 0);
