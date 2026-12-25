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
const expose = `window.__h3x={state:state,h3ApplyTierDefinition:h3ApplyTierDefinition,renderStepPanels:renderStepPanels,renderStepper:renderStepper,renderTierGrid:renderTierGrid,renderMediaSlots:renderMediaSlots,h3TierDef:h3TierDef,mediaSlotsComplete:mediaSlotsComplete,h3DialogueReady:h3DialogueReady,buildFlowMermaid:buildFlowMermaid,h3FrameCount:h3FrameCount,renderFlowDiagram:renderFlowDiagram,renderReview:renderReview,h3OrderedRefs:h3OrderedRefs,h3SlotRoleId:h3SlotRoleId,h3AllowNoImg:h3AllowNoImg,h3StepBlockerReason:h3StepBlockerReason,renderStepBlocker:renderStepBlocker,h3SlotRoleOptions:h3SlotRoleOptions};`;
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

// 12. Diagramma di flusso Mermaid deterministico (senza AI)
const X2 = sandbox.__h3x;
check("12 h3FrameCount replica la formula dei frame H3", X2.h3FrameCount(10) === 243 && X2.h3FrameCount(5) === 124 && X2.h3FrameCount(15) === 362);
X2.state.refImages = [];
X2.state.genForm.extended = undefined;
let mmErr = null, mm = "";
try { mm = X2.buildFlowMermaid(libData, X2.state); } catch (e) { mmErr = e; }
check("13 buildFlowMermaid non lancia eccezioni", mmErr === null && mm.indexOf("flowchart TD") === 0);
check("14 diagramma con tier, template e output", mm.indexOf("Tier: ") >= 0 && mm.indexOf("template") >= 0 && mm.indexOf("Output: 10 s") >= 0);
check("15 diagramma senza riferimenti indica input solo testo", mm.indexOf("solo testo") >= 0 && mm.indexOf("FL2VA") >= 0);
X2.state.refImages = [{ preview: "data:image/png;base64,AAA", data: null, name: "soggetto.png" }];
X2.state.pb.roles = { 0: "character" };
X2.state.genForm.prompt = "Prompt di prova per la review";
mm = X2.buildFlowMermaid(libData, X2.state);
check("16 diagramma con immagine: Picture, ruolo e prompt composto", mm.indexOf("Picture 1") >= 0 && mm.indexOf("character") >= 0 && mm.indexOf("Prompt composto dal template (") >= 0);
check("17 diagramma collega le fasi in ordine (motore, modificatori, regia, campionamento)", ["Motore:", "M1 keyframe:", "M2 ambiente:", "M4 budget:", "Regia:", "Campionamento:"].every((k) => mm.indexOf(k) >= 0));
const badLabels = mm.split("\n").filter((l) => l.indexOf('["') >= 0).map((l) => {
  const a = l.indexOf('["') + 2;
  const b = l.lastIndexOf('"]');
  return b > a ? l.slice(a, b) : "";
}).join("\n");
check("18 etichette del diagramma senza caratteri non validi per mermaid", !/["\[\]{}|]/.test(badLabels));

// 19. Diagramma visivo incorporato: pipeline con anteprime immagini come blocchi feeder
const visual = documentMock.getElementById("rv-flow-visual");
visual.innerHTML = "";
let vdErr = null;
try { X2.renderFlowDiagram(); } catch (e) { vdErr = e; }
check("19 renderFlowDiagram non lancia eccezioni", vdErr === null && visual.innerHTML.length > 0);
check("20 pipeline completa: 5 fasi (input, regia, modificatori, qualità, output)", (visual.innerHTML.match(/class="flow-stage[" ]/g) || []).length === 5 && ["review.stage_input", "review.stage_direction", "review.stage_modifiers", "review.stage_quality", "review.stage_output"].every((k) => visual.innerHTML.indexOf(k) >= 0));
check("21 input: le foto entrano come blocchi singoli verso il blocco Input", visual.innerHTML.indexOf('class="flow-feeder"') >= 0 && visual.innerHTML.indexOf('class="flow-img-item"') >= 0 && visual.innerHTML.indexOf('src="data:image/png;base64,AAA"') >= 0 && visual.innerHTML.indexOf("flow-img-role") >= 0 && visual.innerHTML.indexOf("flow-feeder-link") >= 0);
check("22 fasi collegate da connettori", (visual.innerHTML.match(/class="flow-connector"/g) || []).length === 4);
check("23 chip qualità con motore, formato, durata, frame e seed", ["params.arch", "params.format", "params.duration", "Frame", "params.mp", "params.seed"].every((k) => visual.innerHTML.indexOf(k) >= 0));

// 24. Con avatar e titoli attivi: dialogo e titoli come blocchi verso la fase dedicata
X2.state.pb.avatarEnabled = true;
X2.state.pb.speechText = "Ciao a tutti";
X2.state.pb.titleTracks = [{ text: "Titolo", start: 0, end: 2 }];
X2.renderFlowDiagram();
check("24 fase Avatar & Titoli con dialogo e titolo come feeder", visual.innerHTML.indexOf("review.stage_avatar") >= 0 && visual.innerHTML.indexOf("review.speech") >= 0 && visual.innerHTML.indexOf("review.titles") >= 0 && (visual.innerHTML.match(/class="flow-stage[" ]/g) || []).length === 6);
X2.state.pb.avatarEnabled = false;
X2.state.pb.titleTracks = [];

// 25. Il pannello diagramma è sempre visibile in review e renderReview lo popola
const box = documentMock.getElementById("rv-mermaid-box");
const codeEl = documentMock.getElementById("rv-mermaid-code");
check("25 pannello diagramma visibile di default in review", box.hidden === false);
check("26 renderReview popola diagramma visivo e codice Mermaid", (function () {
  try { X2.state.step = 6; X2.renderReview(); } catch (e) { return false; }
  return visual.innerHTML.indexOf("flow-stage") >= 0 && codeEl.textContent.indexOf("flowchart TD") === 0;
})());

// 27. Regressione dropdown categoria: i ruoli restano allineati alle immagini
//     dopo il flusso "riordino ruoli -> salvataggio -> reload" (storico e progetto).
X2.state.libraryItems = [
  { id: "av-1", name: "Marco", category: "avatars", thumbnail_url: "/a.png", image_count: 1 },
  { id: "sc-1", name: "Studio", category: "scenes", thumbnail_url: "/s.png", image_count: 1 },
  { id: "pr-1", name: "Sneakers", category: "props", thumbnail_url: "/p.png", image_count: 1 },
];
X2.state.tier = "T1_subject_environment";
X2.h3ApplyTierDefinition(libData, X2.state.tier);
X2.state.pb.roles = { 0: "scene", 1: "character", 2: "prop" };
X2.state.refImages = [
  { preview: "data:image/png;base64,AAA", data: null, name: "scena.png" },
  { preview: "data:image/png;base64,BBB", data: null, name: "soggetto.png" },
  { preview: "data:image/png;base64,CCC", data: null, name: "oggetto.png" },
];
const orderedForSubmit = X2.h3OrderedRefs(X2.state.refImages, X2.state.pb.roles);
check("27.1 h3OrderedRefs mette character prima di scene", orderedForSubmit[0].roleId === "character" && orderedForSubmit[1].roleId === "prop" && orderedForSubmit[2].roleId === "scene");
// Il payload di generazione deve salvare i ruoli nell'ordine effettivo di invio.
const refRolesPayload = orderedForSubmit.map((it) => it.roleId);
check("27.2 i ruoli salvati seguono l'ordine di invio", JSON.stringify(refRolesPayload) === JSON.stringify(["character", "prop", "scene"]));

// Dopo il reload dallo storico i ruoli tornano allineati: slot 0 = character (avatars).
X2.state.pb.roles = {};
const restored = {};
refRolesPayload.forEach((rid, i) => { restored[i] = rid; });
X2.state.pb.roles = restored;
X2.state.refImages = [X2.state.refImages[1], X2.state.refImages[2], X2.state.refImages[0]];
single.slotsEl.innerHTML = "";
try { X2.renderMediaSlots(); } catch (e) { check("27.3 render dopo reload senza eccezioni", false); }
const reloadedHtml = single.slotsEl.innerHTML;
check("27.3 render dopo reload senza eccezioni", reloadedHtml.indexOf("media-role") >= 0);
check("27.4 slot 0 (character) filtra la libreria su avatars", reloadedHtml.indexOf("avatars|") >= 0);
// Lo slot 2 (scene) non deve proporre immagini di personaggi.
const sceneSelect = (function () {
  const selects = reloadedHtml.split("media-lib-pick").slice(1);
  return selects.length > 2 ? selects[2] : "";
})();
check("27.5 slot 2 (scene) filtra la libreria su scenes, non avatars", sceneSelect.indexOf("scenes|") >= 0 && sceneSelect.indexOf("avatars|") < 0);

// 28. Il tier applica i ruoli di default sugli slot vuoti (nessun ruolo obsoleto).
//     Solo i ruoli scelti esplicitamente (userRoles) sopravvivono al cambio di tier:
//     i default applicati da un tier precedente non devono ereditarsi.
X2.state.pb.roles = {};
X2.state.pb.userRoles = { 0: "prop" };
X2.h3ApplyTierDefinition(libData, "T1_subject_environment");
check("28.1 gli slot senza immagine ricevono il ruolo di default del tier", X2.state.pb.roles[1] === "scene" && X2.state.pb.roles[2] === "prop");
check("28.2 il ruolo già scelto dallo utente viene conservato", X2.state.pb.roles[0] === "prop");
X2.state.pb.userRoles = { 0: "scene" };
X2.h3ApplyTierDefinition(libData, "T1_subject_environment");
check("28.3 il ruolo non ammesso dallo slot torna al default", X2.state.pb.roles[0] === "character");
X2.state.pb.userRoles = {};

// 31. Regressione: i ruoli devono tornare al loro SLOT, non alle posizioni
//     riordinate dell'invio. Con T1 (subject=character, scene=scene,
//     secondary_prop=prop) submitGeneration() invia nell'ordine
//     character, prop, scene: senza ref_slots il reload assegnava "prop" allo
//     slot scene (libreria props) e "scene" allo slot secondary_prop (scenes).
const ROLE_TO_CAT = (r) => (r === "character" || r === "character2") ? "avatars" : r === "scene" ? "scenes" : (r === "prop" || r === "outfit") ? "props" : null;
X2.state.libraryItems = [
  { id: "av-1", name: "Marco", category: "avatars", thumbnail_url: "/a.png", image_count: 1 },
  { id: "sc-1", name: "Studio", category: "scenes", thumbnail_url: "/s.png", image_count: 1 },
  { id: "pr-1", name: "Sneakers", category: "props", thumbnail_url: "/p.png", image_count: 1 },
];
X2.state.tier = "T1_subject_environment";
X2.state.pb.roles = {};
X2.h3ApplyTierDefinition(libData, X2.state.tier);
X2.state.pb.roles = { 0: "character", 1: "scene", 2: "prop" };
X2.state.refImages = [
  { preview: "data:image/png;base64,AAA", data: null, name: "soggetto.png" },
  { preview: "data:image/png;base64,BBB", data: null, name: "scena.png" },
  { preview: "data:image/png;base64,CCC", data: null, name: "oggetto.png" },
];
const orderedForSlots = X2.h3OrderedRefs(X2.state.refImages, X2.state.pb.roles);
check("31.1 l'ordine di invio riordina per priorita' di ruolo", orderedForSlots.map((it) => it.roleId).join(",") === "character,prop,scene");
check("31.2 ref_slots conserva lo slot di origine di ogni reference", orderedForSlots.map((it) => it.origIdx).join(",") === "0,2,1");

// Ripristino come loadJob(): si usa ref_slots per ricollocare ogni reference.
const slotsPayload = orderedForSlots.map((it) => it.origIdx);
const rolesPayload = orderedForSlots.map((it) => it.roleId);
const reloadedRoles = {};
const reloadedRefs = [];
orderedForSlots.forEach((it, i) => {
  const slotIdx = parseInt(slotsPayload[i], 10);
  reloadedRefs[slotIdx] = X2.state.refImages[it.origIdx];
  reloadedRoles[slotIdx] = rolesPayload[i];
});
X2.state.pb.roles = reloadedRoles;
X2.state.refImages = reloadedRefs;
single.slotsEl.innerHTML = "";
try { X2.renderMediaSlots(); } catch (e) { check("31.3 render dopo reload con ref_slots senza eccezioni", false); }
const slotsHtml = single.slotsEl.innerHTML;
check("31.3 render dopo reload con ref_slots senza eccezioni", slotsHtml.indexOf("media-role") >= 0);
check("31.4 dopo il reload ogni slot ha il ruolo atteso dal tier", X2.state.pb.roles[0] === "character" && X2.state.pb.roles[1] === "scene" && X2.state.pb.roles[2] === "prop");
// Ogni slot deve offrire la libreria della propria categoria.
const picks = slotsHtml.split("media-lib-pick").slice(1);
const pickFor = (n) => picks[n] || "";
check("31.5 lo slot subject offre avatars", pickFor(0).indexOf("avatars|") >= 0 && pickFor(0).indexOf("scenes|") < 0);
check("31.6 lo slot scene offre scenes", pickFor(1).indexOf("scenes|") >= 0 && pickFor(1).indexOf("props|") < 0);
check("31.7 lo slot secondary_prop offre props", pickFor(2).indexOf("props|") >= 0 && pickFor(2).indexOf("scenes|") < 0);

// 32. Ogni template: il ruolo di default di ogni slot deve combaciare con la
//     categoria libreria attesa dal ruolo (nessuno slot mostra la categoria sbagliata).
const expectedCatByTier = {
  T0_single_anchor: ["avatars"],
  T1_subject_environment: ["avatars", "scenes", "props"],
  T2_multi_subject: ["avatars", "avatars", "scenes"],
  T3_attribute_transfer: ["avatars", "props", "scenes"],
  T4_style_transfer: ["avatars", null, "scenes"],
  T5_talking_avatar: ["avatars", "scenes"],
  T6_avatar_reel_overlay: ["avatars", "props", "scenes", "props"],
  T7_avatar_dialogue_duo: ["avatars", "avatars", "scenes"],
  T8_product_showcase: ["props", "scenes", "avatars"],
  T9_animated_slideshow: ["props", "props", "props", "props"],
  T10_tech_spec_promo: ["props", "scenes", "avatars"],
  T12_long_scenes: ["avatars", "scenes", "avatars", "props"],
};
Object.keys(expectedCatByTier).forEach((tierId) => {
  X2.state.tier = tierId;
  X2.state.pb.roles = {};
  X2.state.refImages = [];
  X2.h3ApplyTierDefinition(libData, tierId);
  const defs = libData.tiers[tierId].slots || [];
  const good = defs.every((slot, i) => {
    const role = X2.state.pb.roles[slot.index - 1];
    return ROLE_TO_CAT(role) === expectedCatByTier[tierId][i];
  });
  check("32." + tierId + " i ruoli di default abbinano la libreria corretta", good);
});

// 33. Cambio di tier: i ruoli del tier precedente vengono riallineati ai nuovi slot.
//     T8 ha prop/scene/character; passando a T1 (subject/scene/secondary_prop) il
//     ruolo character che era in terza posizione non e ammesso dallo slot scene.
X2.state.tier = "T8_product_showcase";
X2.state.pb.roles = {};
X2.h3ApplyTierDefinition(libData, "T8_product_showcase");
check("33.1 il tier precedente assegna i ruoli secondo i suoi slot", X2.state.pb.roles[0] === "prop" && X2.state.pb.roles[1] === "scene" && X2.state.pb.roles[2] === "character");
X2.state.tier = "T1_subject_environment";
X2.h3ApplyTierDefinition(libData, "T1_subject_environment");
// Senza scelte esplicite (userRoles vuoto) il nuovo tier applica i suoi default:
// idx0 era prop in T8 ma T1 lo slot subject parte da character; idx2 era character
// in T8 ma T1 lo slot secondary_prop ammette solo prop.
check("33.2 i default del nuovo tier non ereditano i ruoli del tier precedente", X2.state.pb.roles[0] === "character" && X2.state.pb.roles[1] === "scene" && X2.state.pb.roles[2] === "prop");

// 34. Le opzioni di ruolo non si ripetono (animal/vehicle mappano su prop).
const optsT2 = X2.h3SlotRoleOptions(libData, libData.tiers.T2_multi_subject.slots[1]).map((o) => o.id);
check("34.1 le opzioni di ruolo sono univoche", optsT2.join(",") === "character2,prop");

// 35. I default di un tier non devono ereditarsi al tier successivo:
//     T0 ha un solo slot (soggetto) e parte da character, non dal prop lasciato
//     da T1. Solo le scelte esplicite (userRoles) sopravvivono.
X2.state.tier = "T1_subject_environment";
X2.state.pb.roles = {};
X2.state.pb.userRoles = {};
X2.h3ApplyTierDefinition(libData, "T1_subject_environment");
X2.state.pb.roles[0] = "prop";
X2.state.tier = "T0_single_anchor";
X2.h3ApplyTierDefinition(libData, "T0_single_anchor");
check("35.1 il tier nuovo riparte dai suoi default, non dai ruoli del tier precedente", X2.state.pb.roles[0] === "character");
X2.state.pb.userRoles = { 0: "prop" };
X2.h3ApplyTierDefinition(libData, "T0_single_anchor");
check("35.2 la scelta esplicita dell'utente sopravvive al cambio di tier", X2.state.pb.roles[0] === "prop");
X2.state.pb.userRoles = {};

// 29. Banner dei blocchi: mostra in alto il motivo per cui non si puo avanzare,
//     e lo aggiorna in tempo reale quando l'utente completa la selezione.
const blockerBox = documentMock.getElementById("step-blocker");
const blockerText = documentMock.getElementById("step-blocker-text");
X2.state.step = 1;
X2.state.tier = null;
X2.state.refImages = [];
X2.renderStepPanels();
check("29.1 senza tier il banner e visibile con il motivo", blockerBox.hidden === false && blockerText.textContent.length > 0);
const reasonTier = blockerText.textContent;
X2.state.tier = "T1_subject_environment";
X2.h3ApplyTierDefinition(libData, X2.state.tier);
X2.renderStepPanels();
check("29.2 scelto il tier il banner del passo 1 sparisce", blockerBox.hidden === true);

X2.state.step = 2;
X2.state.refImages = [];
X2.renderStepPanels();
check("29.3 senza immagini obbligatorie il banner e visibile", blockerBox.hidden === false && blockerText.textContent.length > 0);
const reasonSlots = blockerText.textContent;
check("29.4 il motivo indica gli slot mancanti", reasonSlots !== reasonTier && reasonSlots.length > 0);
// Completando tutti gli slot obbligatori il banner si aggiorna subito.
const requiredIdx = libData.tiers.T1_subject_environment.slots.filter((s) => s.required).map((s) => s.index - 1);
X2.state.refImages[requiredIdx[0]] = { preview: "data:image/png;base64,AAA", data: null, name: "soggetto.png" };
X2.renderStepPanels();
check("29.5a con un solo slot obbligatorio compilato il banner resta visibile", blockerBox.hidden === false);
requiredIdx.slice(1).forEach((i) => {
  X2.state.refImages[i] = { preview: "data:image/png;base64,BBB", data: null, name: "slot-" + (i + 1) + ".png" };
});
X2.renderStepPanels();
check("29.5 compilati tutti gli slot obbligatori il banner del passo 2 sparisce", blockerBox.hidden === true);

// Lo stesso banner segnala i blocchi del passo 6 (review).
X2.state.step = 6;
X2.state.refImages = [];
X2.state.genForm.arch_mode = "ref2va";
X2.renderStepPanels();
check("29.6 senza immagini il banner del passo 6 segnala il motivo", blockerBox.hidden === false && blockerText.textContent.length > 0);
X2.state.genForm.arch_mode = "fl2va";
X2.renderStepPanels();
check("29.7 con il solo testo il blocco immagini sparisce", blockerBox.hidden === true);
X2.state.genForm.arch_mode = "ref2va";

// 30. allowNoImg: la UI e submitGeneration condividono la stessa regola.
X2.state.genForm.arch_mode = "fl2va";
check("30.1 h3AllowNoImg() vero con arch_mode fl2va", X2.h3AllowNoImg() === true);
X2.state.genForm.arch_mode = "ref2va";
X2.state.catalog = null;
check("30.2 h3AllowNoImg() falso con ref2va e senza enhancer fl2va", X2.h3AllowNoImg() === false);
X2.state.genForm.arch_mode = "auto";
X2.state.catalog = { enhancer_loras: [{ id: "e1", compatible_arch: ["fl2va"] }] };
X2.state.genForm.enabled_enhancers = ["e1"];
check("30.3 h3AllowNoImg() vero in auto con enhancer solo fl2va", X2.h3AllowNoImg() === true);
X2.state.genForm.enabled_enhancers = [];
check("30.4 h3AllowNoImg() falso in auto senza enhancer fl2va", X2.h3AllowNoImg() === false);

console.log("RISULTATO:", passed, "PASS,", failed, "FAIL");
process.exit(failed ? 1 : 0);
