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
check("1 subject_definitions: 2 righe con tag", p1.indexOf("\n<Picture 1>: Subject 1") >= 0 && p1.indexOf("\n<Picture 2>: environment") >= 0);
check("1 summary usa entrambi i tag", p1.indexOf("featuring <Picture 1> inside <Picture 2>") >= 0);
check("1 retention identità fully_preserved (face)", p1.indexOf("<Picture 1> (appears in [Shot 1]): fully_preserved - Keep the face") >= 0);
check("1 retention scena da scene_usage (reference -> partially_preserved)", p1.indexOf("<Picture 2> (appears in [Shot 1]): partially_preserved - Use the scene") >= 0);
check("1 summary con tipo di task [reference generation]", p1.indexOf("summary: [reference generation] ") >= 0);
check("1 lighting iniettato nello shot", p1.indexOf("Volumetric lighting with visible light shafts and soft atmospheric haze.") >= 0 && p1.indexOf("detailed_description:\n[Shot 1]") >= 0);
check("1 detailed inizia con [Shot 1]", p1.indexOf("detailed_description:\n[Shot 1]") >= 0);

// 2. Ruoli duplicati: lista di tag, nessuna sovrascrittura silenziosa
const p2 = build(lib, state({ n: 3, pb: { roles: ["character", "scene", "scene"] } }));
check("2 tag duplicati elencati ('and')", p2.indexOf("<Picture 2> and <Picture 3>") >= 0);

// 3. Retention dinamica: face(fully)+outfit(partially) -> fully_preserved vince (priorità), testi uniti
const p3 = build(lib, state({ pb: { preserve: { face: true, outfit: true, body: false } } }));
console.log("--- p3 retention block ---\n" + p3.split("\n").slice(0, 12).join("\n") + "\n---");
check("3 retention dinamico fully_preserved (priorità)", p3.indexOf("<Picture 1> (appears in [Shot 1]): fully_preserved") >= 0);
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
check("6 due shot con separatore in mezzo", p6.indexOf("[Shot 1] The subject walks.") >= 0 && /\[Shot 2\] At 00:0\d\.\d{3}, the camera cuts to a close-up of <Picture 1>\. Close-up of the face\./.test(p6) && p6.indexOf("[Shot 1] [Shot 1]") < 0);

// 7. Scena senza scene_usage -> default dal ruolo (partially_preserved)
const p7 = build(lib, state({ pb: { sceneUse: "" } }));
check("7 scena default partially_preserved dal ruolo", p7.indexOf("<Picture 2> (appears in [Shot 1]): partially_preserved - Reuse the environment layout") >= 0);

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

// 10. Stile visivo e azione personalizzata
const p10 = build(lib, state({ pb: { style: "photoreal", action: "The character turns toward the camera and smiles." } }));
check("10 stile photoreal iniettato", p10.indexOf("Photorealistic, natural skin texture") >= 0);
check("10 azione personalizzata iniettata", p10.indexOf("The character turns toward the camera and smiles.") >= 0);

// 11. T5_talking_avatar: dialogo <d>, sfondo studio, inquadratura, modalita presenter, lip-sync
const p11 = build(lib, {
  tier: "T5_talking_avatar",
  refImages: [{ data: "x" }],
  pb: {
    template: "talking_avatar", roles: ["character"], preserve: { face: true, outfit: true, body: false },
    sceneUse: "reference", camera: "static", lighting: "studio", music: "none",
    style: "photoreal", action: "", speechText: "Ciao <ragazzi> benvenuti nel nuovo studio!",
    avatarBg: "studio_neutral", avatarFraming: "medium_chest", avatarMode: "presenter",
    textOverlay: "", extra: ""
  }
});
check("11 avatar dialogo <d> presente e sanitizzato", p11.indexOf("<d>Ciao ragazzi benvenuti nel nuovo studio!</d>") >= 0);
check("11 avatar framing chest-up", p11.indexOf("medium chest-up presenter shot") >= 0);
check("11 avatar backdrop studio", p11.indexOf("neutral studio backdrop") >= 0);
check("11 avatar lip-sync rule", p11.indexOf("tightly synchronized to the spoken words") >= 0);
check("11 avatar soundscape parlato e musica N/A", p11.indexOf("overall_soundscape: Clear, natural spoken voice") >= 0 && p11.indexOf("non_diegetic_music: N/A") >= 0);

// 12. M1_keyframe + M4_shot_budget: blocca multi-shot a [Shot 1] e aggiunge anchor
const p12 = build(lib, Object.assign(state({ pb: { template: "mock_multi" } }), {
  tier: "T1_subject_environment",
  modifiers: { m1: "first_frame", m2: "partially_preserved", m3: { video_refs: [], audio_refs: [] }, m4: { duration_sec: 10, max_shots: 3 } }
}));
check("12 M1 blocca [Shot 2] e inietta Keyframe anchor", p12.indexOf("[Shot 1]") >= 0 && p12.indexOf("[Shot 2]") < 0 && p12.indexOf("Keyframe anchor: <Picture 1> anchors the opening frame.") >= 0);

// 13. M2_env_mode fully_preserved blocca lighting override e forza preserve
const p13 = build(lib, Object.assign(state(), {
  tier: "T1_subject_environment",
  modifiers: { m1: "none", m2: "fully_preserved", m3: { video_refs: [], audio_refs: [] }, m4: { duration_sec: 10, max_shots: 3 } }
}));
check("13 M2 fully_preserved congela scena e disabilita lighting", p13.indexOf("<Picture 2> (appears in [Shot 1]): fully_preserved - Keep the scene layout") >= 0 && p13.indexOf("Volumetric lighting") < 0);

// 14. M3_audio_motion: video_refs senza <Picture N> e audio_refs fully_copy -> musica N/A
const p14 = build(lib, Object.assign(state(), {
  tier: "T1_subject_environment",
  modifiers: {
    m1: "none", m2: "partially_preserved",
    m3: { video_refs: [{ name: "walk.mp4", retention: "partially_copy" }], audio_refs: [{ name: "voice.wav", retention: "fully_copy" }] },
    m4: { duration_sec: 10, max_shots: 3 }
  }
}));
check("14 M3 video come <Video 1> senza <Picture N>", p14.indexOf("<Video 1>: motion and camera reference clip (walk.mp4).") >= 0 && p14.indexOf("<Video 1> (appears in [Shot 1]): partially_preserved") >= 0 && p14.indexOf("<Picture 3>") < 0);
check("14 M3 audio fully_copy forza non_diegetic_music N/A", p14.indexOf("<Audio 1>: fully_copy - the soundtrack reuses <Audio 1> exactly.") >= 0 && p14.indexOf("[reference generation + audio reuse]") >= 0 && p14.indexOf("non_diegetic_music: N/A") >= 0);

// 15. Slot 3 prop in T1 integrato in detailed_description (prop ha priorita 3 < scene 5 -> <Picture 2>)
const p15 = build(lib, state({ n: 3, pb: { roles: ["character", "scene", "prop"] } }));
check("15 prop slot 3 integrato nello shot", p15.indexOf("Include <Picture 2> naturally in the scene.") >= 0);

// 16. T6_avatar_reel_overlay: avatar + prop + scena + dialogo <d>
const p16 = build(lib, {
  tier: "T6_avatar_reel_overlay",
  refImages: [{ data: "x" }, { data: "y" }, { data: "z" }],
  pb: {
    template: "avatar_reel", roles: ["character", "prop", "scene"],
    preserve: { face: true, outfit: true, body: false },
    sceneUse: "reference", camera: "static", lighting: "studio", music: "none",
    style: "photoreal", action: "", speechText: "Guarda questo prodotto dal vivo!",
    avatarBg: "studio_neutral", avatarFraming: "medium_chest", avatarMode: "presenter",
    textOverlay: "", extra: ""
  }
});
check("16 T6 Reel integra avatar, prop, scena e dialogo <d>", p16.indexOf("showcasing <Picture 2>") >= 0 && p16.indexOf("Set inside <Picture 3>.") >= 0 && p16.indexOf("<d>Guarda questo prodotto dal vivo!</d>") >= 0);

// 17. T6_avatar_reel_overlay con 2 slide/prop + scena: sequenziamento temporale di entrambi i prop
const p17 = build(lib, {
  tier: "T6_avatar_reel_overlay",
  refImages: [{ data: "x" }, { data: "y" }, { data: "z" }, { data: "w" }],
  pb: {
    template: "avatar_reel", roles: ["character", "prop", "prop", "scene"],
    preserve: { face: true, outfit: true, body: false },
    sceneUse: "reference", camera: "static", lighting: "studio", music: "none",
    style: "photoreal", action: "", speechText: "Ecco la prima e poi la seconda slide.",
    avatarBg: "studio_neutral", avatarFraming: "medium_chest", avatarMode: "presenter",
    textOverlay: "", extra: ""
  }
});
check("17 T6 multi-prop sequenzia Picture 2 e Picture 3 con timestamp", p17.indexOf("showcasing <Picture 2>") >= 0 && p17.indexOf("highlight <Picture 3>") >= 0 && p17.indexOf("Set inside <Picture 4>.") >= 0);

// 18. Titolazioni a tempo (titleTracks)
const p18 = build(lib, {
  tier: "T6_avatar_reel_overlay",
  refImages: [{ data: "x" }, { data: "y" }],
  pb: {
    template: "avatar_reel", roles: ["character", "prop"],
    preserve: { face: true, outfit: true, body: false },
    sceneUse: "none", camera: "static", lighting: "studio", music: "none",
    style: "photoreal", action: "", speechText: "",
    avatarBg: "studio_neutral", avatarFraming: "medium_chest", avatarMode: "presenter",
    titleTracks: [{ start: 1, end: 4, text: "TITOLO PROVA", pos: "lower-third" }],
    textOverlay: "", extra: ""
  }
});
check("18 titleTracks emette titolazione a tempo esatta", p18.indexOf('At 00:01.000 to 00:04.000, display crisp on-screen title text reading "TITOLO PROVA" at lower-third.') >= 0);

// 19. T9_animated_slideshow (3 slide) e T10_tech_spec_promo (prop + scena + titolo)
const p19a = build(lib, {
  tier: "T9_animated_slideshow",
  refImages: [{ data: "s1" }, { data: "s2" }, { data: "s3" }],
  pb: {
    template: "animated_slideshow", roles: ["prop", "prop", "prop"],
    preserve: { face: false, outfit: false, body: false },
    sceneUse: "none", camera: "push_in", lighting: "studio", music: "ambient",
    style: "commercial_clean", action: "", speechText: "",
    titleTracks: [{ start: 0, end: 2.5, text: "SLIDE 1", pos: "top-banner" }],
    textOverlay: "", extra: ""
  }
});
const p19b = build(lib, {
  tier: "T10_tech_spec_promo",
  refImages: [{ data: "p1" }, { data: "sc" }],
  pb: {
    template: "tech_spec_promo", roles: ["prop", "scene"],
    preserve: { face: false, outfit: false, body: false },
    sceneUse: "reference", camera: "orbit", lighting: "studio", music: "upbeat_electronic",
    style: "commercial_clean", action: "", speechText: "",
    titleTracks: [{ start: 1, end: 3.5, text: "4K 60FPS", pos: "lower-third" }],
    textOverlay: "", extra: ""
  }
});
check("19 T9 slideshow sequenzia 3 slide e T10 specs integra prop/scena/titolo", p19a.indexOf("<Picture 1>") >= 0 && p19a.indexOf("highlight <Picture 2>") >= 0 && p19a.indexOf("highlight <Picture 3>") >= 0 && p19b.indexOf("<Picture 1>") >= 0 && p19b.indexOf("<Picture 2>") >= 0 && p19b.indexOf('reading "4K 60FPS"') >= 0);

// 20. T9_animated_slideshow con Avatar Parlante opzionale + layout PiP + testo parlato <d>
const p20 = build(lib, {
  tier: "T9_animated_slideshow",
  refImages: [{ data: "s1" }, { data: "s2" }, { data: "av" }],
  pb: {
    template: "animated_slideshow", roles: ["prop", "prop", "character"],
    preserve: { face: true, outfit: true, body: false },
    sceneUse: "none", camera: "push", lighting: "studio", music: "none",
    style: "commercial_clean", action: "",
    avatarEnabled: true, avatarLayout: "pip_bottom_right",
    avatarMode: "presenter", avatarFraming: "medium_chest", avatarBg: "keep_photo",
    speechText: "Benvenuti alla presentazione!",
    textOverlay: "", extra: ""
  }
});
check("20 T9 con Avatar Parlante PiP e lip-sync integra <Picture 1> overlay, 2 slide e <d>", p20.indexOf("<Picture 1> appears as a clean picture-in-picture talking-head overlay anchored in the bottom-right corner") >= 0 && p20.indexOf("<Picture 2>") >= 0 && p20.indexOf("highlight <Picture 3>") >= 0 && p20.indexOf("<d>Benvenuti alla presentazione!</d>") >= 0 && p20.indexOf("Keep mouth articulation") >= 0);

console.log("RISULTATO:", passed, "PASS,", failed, "FAIL");
process.exit(failed ? 1 : 0);