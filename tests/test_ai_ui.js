// Regressioni per l'integrazione AI (Step 115).
// L'AI deve ricevere il contesto completo della scena (setting, camera, luci,
// stile, azione, dialogo e descrizioni delle immagini), non solo il tier.
const fs = require("fs");
const vm = require("vm");
const path = require("path");

const html = fs.readFileSync(path.join(__dirname, "..", "app", "ui", "index.html"), "utf8");
const i18n = JSON.parse(
  fs.readFileSync(path.join(__dirname, "..", "app", "ui", "static", "i18n.json"), "utf8")
);
const css = fs.readFileSync(
  path.join(__dirname, "..", "app", "ui", "static", "design-system.css"), "utf8"
);
const projectsPy = fs.readFileSync(path.join(__dirname, "..", "app", "projects.py"), "utf8");

let passed = 0;
let failed = 0;
function check(name, cond) {
  if (cond) { passed++; console.log("[PASS]", name); }
  else { failed++; console.log("[FAIL]", name); }
}

function i18nGet(obj, key) {
  return key.split(".").reduce((acc, k) => (acc == null ? undefined : acc[k]), obj);
}

// --- Estrazione del codice reale dal markup ---------------------------------
const ctxStart = html.indexOf("function h3AiRefList(){");
check("37.1 h3AiContext() e' definito nel markup", ctxStart >= 0 && html.indexOf("function h3AiContext(extra){") > ctxStart);

const ctxEnd = html.indexOf("\n}", html.indexOf("return parts.join('\\n');", ctxStart)) + 2;
// I tag <Picture N> seguono l'ordinamento per ruolo: serve anche h3OrderedRefs.
const ordStart = html.indexOf("function h3OrderedRefs(refImages,roleAssignments){");
const ordCode = html.slice(ordStart, html.indexOf("\n}", ordStart) + 2);
const ctxCode = "var H3_ROLE_PRIORITY={character:0,character2:1,outfit:2,prop:3,style:4,scene:5};\n"
  + "var H3_DEFAULT_STYLES={};\nfunction h3FramesForDuration(){ return 124; }\n"
  + ordCode + "\n" + html.slice(ctxStart, ctxEnd).replace(/\r\n/g, "\n");

const sandbox = {
  console,
  state: {
    tier: "T1_subject_environment",
    refImages: [
      { name: "marco.png", libDesc: "uomo 35 anni con occhiali neri e polo scura" },
      { name: "studio.png", libDesc: "studio moderno con banco in legno" },
      null,
    ],
    pb: {
      template: "character_scene",
      sceneUse: "reference",
      camera: "push_in",
      lighting: "volumetric",
      style: "live_action",
      music: "ambient",
      action: "cammina verso la camera",
      extra: "mancina in tasca",
      speechText: "Buongiorno a tutti",
      textOverlay: "MARCO PRESENTER",
      titleTracks: [{ start: 0, text: "Presentazione" }],
      roles: { 0: "character", 1: "scene" },
    },
  },
};
vm.createContext(sandbox);
vm.runInContext(ctxCode + "\nthis.ctx=h3AiContext;", sandbox);

const ctx = sandbox.ctx();

// --- Contesto passato all'AI -------------------------------------------------
check("37.2 il contesto include il tier", ctx.includes("T1_subject_environment"));
check("37.3 il contesto include l'uso della scena", ctx.includes("scene use: reference"));
check("37.4 il contesto include la camera", ctx.includes("camera: push_in"));
check("37.5 il contesto include le luci", ctx.includes("lighting: volumetric"));
check("37.6 il contesto include lo stile", ctx.includes("style: live_action"));
check("37.7 il contesto include la musica", ctx.includes("music: ambient"));
check("37.8 il contesto include l'azione", ctx.includes("cammina verso la camera"));
check("37.9 il contesto include le note extra", ctx.includes("mancina in tasca"));
check("37.10 il contesto include il dialogo", ctx.includes("Buongiorno a tutti"));
check("37.11 il contesto include il testo sovrapposto", ctx.includes("MARCO PRESENTER"));
check("37.12 il contesto include i titoli", ctx.includes("title tracks: 1"));
check("37.13 il contesto include le descrizioni delle immagini", ctx.includes("uomo 35 anni con occhiali neri") && ctx.includes("studio moderno con banco in legno"));
check("37.14 il contesto include i ruoli delle immagini", ctx.includes("(character)") && ctx.includes("(scene)"));
check("37.15 il contesto non include gli slot vuoti", !ctx.includes("<Picture 3>"));
check("37.15b il contesto usa i tag reali <Picture N>", ctx.includes("<Picture 1> (character)") && ctx.includes("<Picture 2> (scene)"));
check("37.15c il contesto include la durata effettiva", ctx.includes("effective duration: 5.17 s (124 frames"));
check("37.16 il contesto accetta un extra", sandbox.ctx("nota aggiuntiva").includes("nota aggiuntiva"));

// --- Pulsanti e markup -------------------------------------------------------
check("37.17 esiste il pulsante 'Migliora prompt'", html.indexOf('id="pe-ai-enhance"') >= 0);
check("37.18 il pulsante e' ai-only (nascosto senza AIMODE)", /id="pe-ai-enhance"[^>]*class="[^"]*ai-only/.test(html));
check("37.19 il pulsante e' cablato", html.indexOf("safeOn('pe-ai-enhance','onclick'") >= 0);
check("37.20 esiste la funzione aiEnhancePrompt", html.indexOf("async function aiEnhancePrompt(btn){") >= 0);
check("37.21 aiEnhancePrompt segna il prompt come modificato", /async function aiEnhancePrompt\(btn\)\{[\s\S]*?state\.promptEdited=true/.test(html));
check("37.22 aiEnhancePrompt aggiorna il campo f-prompt", /async function aiEnhancePrompt\(btn\)\{[\s\S]*?fp\.value=d\.text/.test(html));
check("37.23 aiEnhancePrompt usa kind 'prompt'", /async function aiEnhancePrompt\(btn\)\{[\s\S]*?kind:'prompt'/.test(html));
check("37.24 aiEnhancePrompt passa il contesto", /async function aiEnhancePrompt\(btn\)\{[\s\S]*?context:h3AiContext\(/.test(html));

check("37.25 aiEnhanceField usa il contesto completo", /async function aiEnhanceField\([^)]*\)\{[\s\S]*?context:h3AiContext\(\)/.test(html));
check("37.26 aiEnhanceField non usa piu' solo il tier", !/context:state\.tier\|\|''/.test(html));

check("37.27 aiComposePrompt include la scena", /var spec=\{[\s\S]*?scene:\{use:/.test(html));
check("37.28 aiComposePrompt include l'azione", /var spec=\{[\s\S]*?action:pb\.action/.test(html));
check("37.29 aiComposePrompt include il dialogo", /var spec=\{[\s\S]*?spoken_dialogue:pb\.speechText/.test(html));
check("37.30 aiComposePrompt include il prompt corrente", /var spec=\{[\s\S]*?current_prompt:[^\n]*state\.genForm\.prompt/.test(html));

// --- Vision per-foto ----------------------------------------------------------
check("37.31 esiste aiDescribeSlot per le immagini degli slot", html.indexOf("async function aiDescribeSlot(idx,btn){") >= 0);
check("37.32 aiDescribeSlot salva la descrizione nello slot", /async function aiDescribeSlot\([^)]*\)\{[\s\S]*?img\.libDesc=d\.description/.test(html));
check("37.33 lo slot ha il pulsante Descrivi", html.indexOf("data-describe-idx=") >= 0);
check("37.34 il pulsante Descrivi e' ai-only", /data-describe-idx="[^"]*"[^>]*class="[^"]*ai-only/.test(html) || /class="[^"]*ai-only[^"]*"[^>]*data-describe-idx="/.test(html));
check("37.35 il pulsante Descrivi e' cablato", html.indexOf("querySelectorAll('[data-describe-idx]')") >= 0 && html.indexOf("aiDescribeSlot(parseInt(btn.dataset.describeIdx,10)") >= 0);

check("37.36 aiDescribeLibPhoto descrive tutte le foto", /async function aiDescribeLibPhoto\(btn\)\{[\s\S]*?for\(var i=0;i<imgs\.length;i\+\+\)/.test(html));
check("37.37 la descrizione viene salvata per singola immagine", /imgs\[i\]\.description=d\.description/.test(html));

check("37.38 il dettaglio libreria viene caricato anche con una sola foto", !/if\(Number\(item\.image_count\|\|0\)>1\)\{/.test(html));
check("37.39 le descrizioni per-foto vengono lette dall'API", html.indexOf("libDescs.push(one.description||'');") >= 0);
check("37.40 lo slot usa la descrizione della foto scelta", html.indexOf("var slotDesc=(libDescs[libIndex]||item.description||'');") >= 0);
check("37.41 la descrizione segue il cambio foto", html.indexOf("im.libDesc=im.libDescs[n]||'';") >= 0);
check("37.42 il backend salva la description per immagine", fs.readFileSync(path.join(__dirname, "..", "app", "resource_library.py"), "utf8").includes('"description": str(img.get("description") or "").strip()'));

// --- Badge e CSS --------------------------------------------------------------
check("37.43 esiste il badge 'AI' sulla foto descritta", html.indexOf("lib-img-desc-badge") >= 0);
check("37.44 il badge ha il CSS dedicato", css.includes(".lib-img-desc-badge") >= 0);
check("37.45 il pulsante Descrivi ha il CSS dedicato", css.includes(".media-describe") >= 0);

// --- i18n ---------------------------------------------------------------------
check("37.46 i18n ai.enhance_prompt completo", (() => {
  const e = i18nGet(i18n, "ai.enhance_prompt");
  return !!e && !!e.it && !!e.en;
})());
check("37.47 i18n media.describe_ai completo", (() => {
  const e = i18nGet(i18n, "media.describe_ai");
  return !!e && !!e.it && !!e.en;
})());

// --- Flusso descrizione -> slot -> prompt finale ------------------------------
// La descrizione prodotta dall'AI Vision per una foto deve comparire nel
// prompt finale: e' il punto in cui il risultato dell'AI diventa contenuto.
const buildStart = html.indexOf("function buildComposedPrompt(lib,params){");
check("37.49 buildComposedPrompt e' definito nel markup", buildStart >= 0);

const descLine = html.slice(buildStart, buildStart + 12000).match(/var libDesc=[^\n]+/);
check("37.50 buildComposedPrompt legge libDesc dell'immagine", !!descLine && descLine[0].includes("libDesc"));
check("37.51 la descrizione finisce in subject_definitions", html.includes("out.push('<Picture '+(i+1)+'>: '+h3Norm(role.definition)+libDesc+'.');"));
check("37.51b aiComposePrompt invia il prompt locale come base", /var spec=\{[\s\S]*?baseline_prompt:baseline/.test(html));
check("37.51c aiComposePrompt usa i tag ordinati", /var spec=\{[\s\S]*?refs:h3AiRefList\(\)/.test(html));

// Verifica eseguita sul codice reale: la descrizione Vision deve comparire
// nel prompt composto.
const libReal = JSON.parse(
  fs.readFileSync(path.join(__dirname, "..", "app", "data", "prompt_library.json"), "utf8")
);
const blockStart = html.indexOf("var H3_ROLE_AFFINITY");
const blockEnd = html.indexOf("async function submitGeneration");
const composeSandbox = { console };
composeSandbox.notify = function () {};
composeSandbox.document = { getElementById: function () { return { value: "" }; } };
composeSandbox.state = {};
vm.createContext(composeSandbox);
vm.runInContext(html.slice(blockStart, blockEnd), composeSandbox);
const composed = composeSandbox.buildComposedPrompt(libReal, {
  tier: "T1_subject_environment",
  pb: {
    template: "character_scene", roles: { 0: "character", 1: "scene" },
    preserve: { face: true, outfit: false, body: false }, sceneUse: "reference",
    camera: "push", lighting: "volumetric", music: "ambient",
    action: "walks forward", extra: "", speechText: "", titleTracks: [], avatarFraming: "auto",
  },
  modifiers: { m1: "none", m2: "partially_preserved", m4: { duration_sec: 10, max_shots: 3 } },
  refImages: [
    { data: "x", name: "marco.png", libDesc: "uomo 35 anni con occhiali neri e polo scura" },
    { data: "x", name: "studio.png", libDesc: "studio moderno con banco in legno e luci fredde" },
  ],
});
check("37.52 la descrizione Vision del personaggio è nel prompt finale", composed.includes("uomo 35 anni con occhiali neri"));
check("37.53 la descrizione Vision della scena è nel prompt finale", composed.includes("studio moderno con banco in legno"));

// --- Persistenza delle descrizioni AI -----------------------------------------
// La descrizione di una reference entra nel prompt composto: se non viene
// salvata con il progetto (o con il job), riaprendo cambia il prompt.
check("37.59 il salvataggio del progetto include la description", html.indexOf("description: img.libDesc||''") >= 0);
check("37.60 l'apertura del progetto ripristina la description", html.indexOf("libDesc:a.description||''") >= 0);
check("37.61 gli overrides del job salvano le descrizioni", html.indexOf("ref_descriptions:ordered.map") >= 0);
check("37.62 il caricamento dallo storico ripristina le descrizioni", html.indexOf("libDesc:descList[si]||''") >= 0);
check("37.63 il backend projects salva la description negli asset", /"description":\s*str\(ref\.get\("description"\)/.test(projectsPy));

// --- Ripristino dei prompt di sistema -----------------------------------------
// Il config salvato su disco conserva i prompt vecchi: senza un modo per
// recuperare i default aggiornati le nuove istruzioni non arriverebbero mai.
check("37.54 esiste il pulsante di ripristino", html.indexOf('id="btn-ai-p-reset"') >= 0);
check("37.55 il pulsante e' cablato", html.indexOf("safeOn('btn-ai-p-reset','onclick'") >= 0);
check("37.56 esiste la funzione resetAIPrompts", html.indexOf("async function resetAIPrompts(btn){") >= 0);
check("37.57 resetAIPrompts chiama l'endpoint dei default", html.indexOf("api('/api/v1/ai/default-prompts')") >= 0);
check("37.58 resetAIPrompts riempie i 4 campi prompt", ["vision_describe", "enhance_text", "compose_ref2va", "mermaid_flow"].every((k) => html.indexOf(k) >= 0));

// --- Coerenza delle chiavi referenziate nel markup ----------------------------
const markupKeys = new Set();
for (const m of html.matchAll(/data-i18n(?:-ph|-aria)?="([^"]+)"/g)) markupKeys.add(m[1]);
const missing = [...markupKeys].filter((k) => !i18nGet(i18n, k));
check("37.48 tutte le chiavi i18n del markup esistono" + (missing.length ? " (mancano: " + missing.join(", ") + ")" : ""), missing.length === 0);

console.log("RISULTATO:", passed, "PASS,", failed, "FAIL");
process.exit(failed ? 1 : 0);
