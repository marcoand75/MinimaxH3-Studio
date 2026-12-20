/* Test della durata libera (M4 · Personalizzata) e della "durata originale" Character Swap:
   arrotondamento 17n+5 identico al nodo 131 / compute_h3_frame_length (Python),
   bucket tagli per durate libere, cap sul video sorgente.
   Uso: node tests/test_duration_ui.js */
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const ROOT = path.join(__dirname, "..");
const html = fs.readFileSync(path.join(ROOT, "app", "ui", "index.html"), "utf8").replace(/\r\n/g, "\n");
function slice(a, b) {
  const s = html.indexOf(a), e = html.indexOf(b, s + 1);
  if (s < 0 || e < 0) { console.error("BLOCCO NON TROVATO", a, b); process.exit(1); }
  return html.slice(s, e);
}
const lib = JSON.parse(fs.readFileSync(path.join(ROOT, "app", "data", "prompt_library.json"), "utf8"));
const i18n = JSON.parse(fs.readFileSync(path.join(ROOT, "app", "ui", "static", "i18n.json"), "utf8"));

let passed = 0, failed = 0;
function check(name, cond, extra) {
  if (cond) { passed++; console.log("[PASS]", name); }
  else { failed++; console.log("[FAIL]", name, extra === undefined ? "" : extra); }
}

const sandbox = { console, LANG: "it", I18N: i18n };
sandbox.state = { genForm: { arch_mode: "auto", duration_sec: 10, duration_mode: "preset" }, modifiers: { m1: "none", m4: { duration_sec: 10, max_shots: 3 } }, promptLibrary: lib, tier: "T1_subject_environment", sourceVideo: null };
vm.createContext(sandbox);
vm.runInContext(slice("function t(key)", "function esc("), sandbox);
vm.runInContext(slice("function h3MaxSourceFrames", "var ws=null;"), sandbox);
vm.runInContext(slice("function h3TierDef", "\n}\n") + "\n}\n", sandbox);
vm.runInContext(slice("var H3_DUR_MIN", "function h3ApplyTierDefinition"), sandbox);
vm.runInContext(slice("function h3M4CustomHint", "function renderModifierGrid"), sandbox);

// Riferimento Python: raw=max(5,round(s*24)); raw+(5-raw%17)%17 (modulo sempre positivo)
function pyFrames(sec) { const raw = Math.max(5, Math.round(sec * 24)); return raw + (((5 - (raw % 17)) % 17) + 17) % 17; }
let allOk = true;
for (let s = 1; s <= 15.001; s += 0.1) {
  const f = sandbox.h3FramesForDuration(s);
  if (f !== pyFrames(s) || (f - 5) % 17 !== 0 || f < Math.round(s * 24)) { allOk = false; console.log("  mismatch", s, f); }
}
check("1 h3FramesForDuration = regola Python, 17n+5, mai per difetto (1..15 s)", allOk);
check("2 6 s -> 158 frame (prima la UI calcolava 141)", sandbox.h3FramesForDuration(6) === 158);
check("3 15 s -> 362 frame (max addestramento)", sandbox.h3FramesForDuration(15) === 362);
check("4 durata effettiva 7.3 s -> 7.29 s (175 frame)", sandbox.h3EffectiveDurationSec(7.3) === 7.29);

check("5 bucket: 7 s -> fascia 5", sandbox.h3M4BucketKey(7) === "5");
check("6 bucket: 12.5 s -> fascia 10", sandbox.h3M4BucketKey(12.5) === "10");
check("7 bucket: 15 s -> fascia 15", sandbox.h3M4BucketKey(15) === "15");
check("8 max shot T1 a 12 s = quelli dei 10 s", sandbox.h3EffectiveMaxShots(lib, "T1_subject_environment", 12, "none") === sandbox.h3EffectiveMaxShots(lib, "T1_subject_environment", 10, "none"));
check("9 max shot preset invariati (T0 5/10/15 = 1/2/3)", [5, 10, 15].map(d => sandbox.h3EffectiveMaxShots(lib, "T0_single_anchor", d, "none")).join() === "1,2,3");

// Durata personalizzata Ref2VA
check("10 custom 7.3 applicata", sandbox.h3ApplyCustomDuration("7,3") === true && sandbox.state.genForm.duration_sec === 7.3 && sandbox.state.genForm.duration_mode === "custom");
sandbox.h3ApplyCustomDuration(40);
check("11 custom clamp a 15 s", sandbox.state.genForm.duration_sec === 15);
sandbox.h3ApplyCustomDuration(0.2);
check("12 custom clamp a 1 s", sandbox.state.genForm.duration_sec === 1);
check("13 custom non numerica ignorata", sandbox.h3ApplyCustomDuration("abc") === false);
check("14 hint custom mostra i frame di produzione", sandbox.h3M4CustomHint(7.3).indexOf("175") >= 0);
check("15 hint avvisa sotto il range addestrato", sandbox.h3M4CustomHint(3).indexOf("5 s") >= 0);

// Character Swap
sandbox.state.genForm.arch_mode = "char_swap";
sandbox.state.sourceVideo = { filename: "src.mp4", duration_sec: 11, frames_at_24fps: 264, max_frames: 260 };
check("16 durata originale applicata (260 frame, 10.83 s)", sandbox.h3ApplySourceDuration() === true && sandbox.state.genForm.char_swap_frames === 260 && sandbox.state.genForm.duration_mode === "source" && sandbox.state.genForm.duration_sec === 10.83);
sandbox.state.sourceVideo = { filename: "long.mp4", duration_sec: 40, frames_at_24fps: 960, max_frames: 345 };
sandbox.h3ApplySourceDuration();
check("17 durata originale > max modello -> 345 frame", sandbox.state.genForm.char_swap_frames === 345);
sandbox.state.sourceVideo = { filename: "src.mp4", duration_sec: 11, frames_at_24fps: 264, max_frames: 260 };
sandbox.h3ApplyCustomDuration(20);
check("18 custom CS limitata al sorgente (260 frame)", sandbox.state.genForm.char_swap_frames === 260);
sandbox.h3ApplyCustomDuration(6);
check("19 custom CS 6 s -> 158 frame (per eccesso)", sandbox.state.genForm.char_swap_frames === 158, sandbox.state.genForm.char_swap_frames);
sandbox.h3ApplyCustomDuration(1);
check("20 custom CS min 3.75 s -> 90 frame", sandbox.state.genForm.char_swap_frames === 90);
sandbox.state.sourceVideo = null;
check("21 durata originale senza video -> rifiutata", sandbox.h3ApplySourceDuration() === false);

console.log("\nRISULTATO: " + passed + " PASS, " + failed + " FAIL");
process.exit(failed ? 1 : 0);
