/* Test della logica di composizione prompt (buildComposedPrompt) estratta
   da app/ui/index.html: nessuna dipendenza dal browser (mock di state/lib).
   Uso: node tests/test_compose_prompt.js  (richiede node) */
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const ROOT = path.join(__dirname, "..");
const html = fs.readFileSync(path.join(ROOT, "app", "ui", "index.html"), "utf8");
const start = html.indexOf("var H3_ROLE_AFFINITY");
const end = html.indexOf("async function submitGeneration");
if (start < 0 || end < 0 || end <= start) {
  console.error("BLOCCO JS NON TROVATO", { start, end });
  process.exit(1);
}
const block = html.slice(start, end);
const lib = JSON.parse(fs.readFileSync(path.join(ROOT, "app", "data", "prompt_library.json"), "utf8"));

let passed = 0, failed = 0;
function check(name, cond) {
  if (cond) { passed++; console.log("[PASS]", name); }
  else { failed++; console.log("[FAIL]", name); }
}

const sandbox = { console };
sandbox.notify = function () {};
sandbox.document = { getElementById: function () { return { value: "" }; } };
sandbox.state = {};
vm.createContext(sandbox);
vm.runInContext(block, sandbox);
const build = sandbox.buildComposedPrompt;

function state(overrides) {
  const base = {
    refImages: new Array((overrides && overrides.n) || 2).fill({ data: "x" }),
    pb: Object.assign(
      {
        template: "character_scene", roles: [], preserve: { face: true, outfit: false, body: false },
        sceneUse: "reference", camera: "push", lighting: "volumetric", music: "ambient",
        textOverlay: "", extra: "",
      },
      (overrides && overrides.pb) || {}
    ),
  };
  return base;
}

// 1. Base: 6 sezioni, tag ordine, retention face fully_preserved, scena da scene_usage
const p1 = build(lib, state());
check("1 sezioni obbligatorie presenti", sandbox.H3_REQUIRED_SECTIONS.every((s) => p1.indexOf(s + ":") >= 0));
check("1 subject_definitions: 2 righe con tag", p1.indexOf("* image_1: <Picture 1>") >= 0 && p1.indexOf("* image_2: <Picture 2>") >= 0);
check("1 summary usa entrambi i tag", p1.indexOf("featuring <Picture 1> inside <Picture 2>") >= 0);
check("1 retention identità fully_preserved (face)", p1.indexOf("* <Picture 1>: fully_preserved — Keep the face") >= 0);
check("1 retention scena da scene_usage (reference)", p1.indexOf("* <Picture 2>: reference — Use the scene") >= 0);
check("1 lighting iniettato nello shot", p1.indexOf("Volumetric lighting with visible light shafts and soft atmospheric haze.") >= 0 && p1.indexOf("detailed_description:\n[Shot 1]") >= 0);
check("1 detailed inizia con [Shot 1]", p1.indexOf("detailed_description:\n[Shot 1]") >= 0);

// 2. Ruoli duplicati: lista di tag, nessuna sovrascrittura silenziosa
const p2 = build(lib, state({ n: 3, pb: { roles: ["character", "scene", "scene"] } }));
check("2 tag duplicati elencati ('and')", p2.indexOf("<Picture 2> and <Picture 3>") >= 0);

// 3. Retention dinamica: face(fully)+outfit(partially) -> fully_preserved vince (priorità), testi uniti
const p3 = build(lib, state({ pb: { preserve: { face: true, outfit: true, body: false } } }));
console.log("--- p3 retention block ---\n" + p3.split("\n").slice(0, 12).join("\n") + "\n---");
check("3 retention dinamico fully_preserved (priorità)", p3.indexOf("* <Picture 1>: fully_preserved") >= 0);
check("3 testi flag uniti", p3.indexOf("Keep the face") >= 0 && p3.indexOf("Keep clothing") >= 0);

// 4. Placeholder ruolo obbligatorio mancante -> errore esplicito
const libOutfit = JSON.parse(JSON.stringify(lib));
libOutfit.templates.push({ id: "mock_outfit", name: "M", desc: "M", roles: ["outfit"], summary: "{character} wears {outfit}.", retention: "", shots: "{shot} of {outfit}." });
let err4 = "";
try { build(libOutfit, state({ n: 1, pb: { template: "mock_outfit" } })); } catch (e) { err4 = e.message; }
check("4 errore ruolo mancante ({outfit})", err4.indexOf("Ruolo obbligatorio del template mancante: {outfit}") >= 0);

// 5. Sanitizzazione spazi/a capo nei campi liberi
const p5 = build(lib, state({ pb: { extra: "riga uno\n    riga   due", textOverlay: "Ciao\n  mondo" } }));
check("5 extra inline normalizzato nello shot", p5.indexOf("with riga uno riga due.") >= 0);
check("5 text overlay normalizzato", p5.indexOf("On-screen text: \"Ciao mondo\".") >= 0);

// 6. shot_separator solo con più shot espliciti
const libMulti = JSON.parse(JSON.stringify(lib));
libMulti.templates.push({ id: "mock_multi", name: "M", desc: "M", roles: ["character"], summary: "{character} moves.", retention: "", shots: "[Shot 1] The subject walks. [Shot 2] Close-up of the face." });
const p6 = build(libMulti, state({ pb: { template: "mock_multi" } }));
check("6 due shot con separatore in mezzo", p6.indexOf("[Shot 1] The subject walks.") >= 0 && p6.indexOf("At 00:05.000, the camera cuts to a close-up of <Picture 1>.") >= 0 && p6.indexOf("[Shot 2] Close-up of the face.") >= 0);

// 7. Scena senza scene_usage -> default dal ruolo (partially_preserved)
const p7 = build(lib, state({ pb: { sceneUse: "" } }));
check("7 scena default partially_preserved dal ruolo", p7.indexOf("* <Picture 2>: partially_preserved — Reuse the environment layout") >= 0);

// 8. {character2} risolto (era non gestito); senza scena obbligatoria -> errore esplicito
let err8 = "";
try { build(lib, state({ pb: { roles: ["character", "character2"], template: "two_characters" } })); } catch (e) { err8 = e.message; }
check("8 template obbligatorio {scene} senza immagine scena -> errore", err8.indexOf("mancante: {scene}") >= 0);
const p8b = build(lib, state({ n: 3, pb: { roles: ["character", "character2", "scene"], template: "two_characters" } }));
check("8b character2 sostituito con la 2ª immagine", p8b.indexOf("<Picture 2>") >= 0 && p8b.indexOf("{character2}") < 0 && p8b.indexOf("mancante") < 0);

// 9. Placeholder sconosciuto in template mock -> errore di coerenza
const libBad = JSON.parse(JSON.stringify(lib));
libBad.templates.push({ id: "mock_bad", name: "B", desc: "B", roles: ["character"], summary: "{carattere} shot.", retention: "", shots: "" });
let err9 = "";
try { build(libBad, state({ pb: { template: "mock_bad" } })); } catch (e) { err9 = e.message; }
check("9 placeholder sconosciuto rifiutato", err9.indexOf("{carattere}") >= 0);

console.log("RISULTATO:", passed, "PASS,", failed, "FAIL");
process.exit(failed ? 1 : 0);