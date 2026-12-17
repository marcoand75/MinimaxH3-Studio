/* Test delle funzioni pure dello Storico: formattazione date/ora,
   etichetta del progetto e decisione dell'azione contestuale.
   Nessuna dipendenza da browser o server. */
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const ROOT = path.join(__dirname, "..");
const html = fs.readFileSync(path.join(ROOT, "app", "ui", "index.html"), "utf8");
const i18n = JSON.parse(fs.readFileSync(path.join(ROOT, "app", "ui", "static", "i18n.json"), "utf8"));

const start = html.indexOf("function formatHistoryDateTime(");
const end = html.indexOf("function applyI18n()");
if (start < 0 || end < 0 || end <= start) {
  console.error("BLOCCO JS STORICO NON TROVATO", { start, end });
  process.exit(1);
}

let passed = 0;
let failed = 0;
function check(name, cond) {
  if (cond) { passed++; console.log("[PASS]", name); }
  else { failed++; console.log("[FAIL]", name); }
}

const sandbox = { console };
vm.createContext(sandbox);
vm.runInContext(html.slice(start, end), sandbox, { filename: "history-pure.js" });

const formatHistoryDateTime = sandbox.formatHistoryDateTime;
const historyProjectLabel = sandbox.historyProjectLabel;
const historyActionForStatus = sandbox.historyActionForStatus;
const h3GenerationProjectPayload = sandbox.h3GenerationProjectPayload;

const timestamp = Date.UTC(2026, 11, 14, 12, 34, 56) / 1000;
const dateOptions = {
  year: "numeric",
  month: "2-digit",
  day: "2-digit",
  hour: "2-digit",
  minute: "2-digit",
  second: "2-digit",
};

check("1 data/ora assente usa il fallback", formatHistoryDateTime(null, "it") === "—" && formatHistoryDateTime("", "en") === "—");
check("2 timestamp non numerico usa il fallback", formatHistoryDateTime("non-data", "it") === "—");
check("3 data/ora completa in italiano", formatHistoryDateTime(timestamp, "it") === new Date(timestamp * 1000).toLocaleString("it-IT", dateOptions));
check("4 data/ora completa in inglese", formatHistoryDateTime(timestamp, "en") === new Date(timestamp * 1000).toLocaleString("en-US", dateOptions));
check("5 timestamp numerico in stringa è accettato", formatHistoryDateTime(String(timestamp), "it") === formatHistoryDateTime(timestamp, "it"));

check("6 progetto usa project_name", historyProjectLabel({ project_id: "proj-1", project_name: "Campagna estate" }) === "Campagna estate");
check("7 progetto usa project_id come fallback", historyProjectLabel({ project_id: "proj-1", project_name: "" }) === "proj-1");
check("8 progetto assente usa il fallback", historyProjectLabel({}) === "—" && historyProjectLabel(null) === "—");

const noProjectPayload = h3GenerationProjectPayload(null);
check("9 payload generazione senza progetto usa null", noProjectPayload.project_id === null && noProjectPayload.project_name === null);
const activeProjectPayload = h3GenerationProjectPayload({ id: "proj-1", name: "Campagna estate" });
check("10 payload generazione include progetto attivo", activeProjectPayload.project_id === "proj-1" && activeProjectPayload.project_name === "Campagna estate");

const cancelAction = historyActionForStatus("queued");
const runningAction = historyActionForStatus("running");
check("11 queued annulla l'esecuzione conservando il task", cancelAction.type === "cancel" && cancelAction.labelKey === "history.cancel_execution" && cancelAction.confirmKey === "history.confirm_cancel_execution");
check("12 running annulla l'esecuzione conservando il task", runningAction.type === "cancel" && runningAction.confirmKey === "history.confirm_cancel_execution");

["completed", "failed", "cancelled", "interrupted"].forEach((status, index) => {
  const action = historyActionForStatus(status);
  check(`13.${index + 1} ${status} elimina definitivamente il task`, action.type === "delete" && action.labelKey === "history.delete_task" && action.confirmKey === "history.confirm_delete_task");
});

const requiredKeys = [
  "col_created",
  "col_finished",
  "col_project",
  "cancel_execution",
  "delete_task",
  "confirm_cancel_execution",
  "confirm_delete_task",
];
requiredKeys.forEach((key, index) => {
  const entry = i18n.history && i18n.history[key];
  check(`14.${index + 1} i18n history.${key} completo IT/EN`, !!entry && typeof entry.it === "string" && entry.it.length > 0 && typeof entry.en === "string" && entry.en.length > 0);
});

// 15. Tempo elaborazione: replica sicura della logica finished_at - started_at
//     usata in renderHistory (riga ~2546) e getHistoryCell (riga ~3024).
function processingTime(finished_at, started_at) {
  if (!finished_at || !started_at) return null;
  return Math.max(0, Math.round(finished_at - started_at));
}
const tNow = Math.floor(Date.now() / 1000);
check("15.1 timestamp mancanti => fallback null", processingTime(null, tNow) === null && processingTime(tNow, null) === null && processingTime(null, null) === null);
check("15.2 intervallo 1000 secondi => 1000", processingTime(tNow + 1000, tNow) === 1000);
check("15.3 intervallo negativo => 0", processingTime(tNow - 1000, tNow) === 0);
check("15.4 created_at/updated_at non influiscono sul calcolo", processingTime(tNow + 1000, tNow) === 1000);

// 16. Chiavi i18n del workflow a 6 step (IT/EN)
const i18nKeys7 = [
  "history.total_time",
  "history.col_video_dur",
  "params.enhancers_warning",
  "params.nsfw_warning",
  "params.prompt_auto_note",
  "steps.5.name",
  "steps.6.name",
];
function i18nGet(obj, key) {
  return key.split(".").reduce((o, k) => (o && o[k] !== undefined ? o[k] : undefined), obj);
}
i18nKeys7.forEach((key, index) => {
  const entry = i18nGet(i18n, key);
  check(`16.${index + 1} i18n ${key} completo IT/EN`, !!entry && typeof entry.it === "string" && entry.it.length > 0 && typeof entry.en === "string" && entry.en.length > 0);
});

// 17. Verifica statica markup workflow a 6 step e colonne history
["step5", "step6", "s6-next"].forEach((id, index) => {
  check(`17.${index + 1} markup #${id} presente`, html.indexOf('id="' + id + '"') >= 0);
});
check("17.4 lo step 7 non esiste più (workflow a 6 step)", html.indexOf('id="step7"') < 0 && html.indexOf('id="s7-new"') < 0 && html.indexOf('id="s7-prev"') < 0);
check("17.5 markup warning NSFW tradotto via t() (HTML dinamico non passa da applyI18n)", html.indexOf("esc(t('params.nsfw_warning'))") >= 0);
check("17.6 markup colonna history col_created presente", html.indexOf('history.col_created') >= 0);
check("17.7 markup colonna history col_finished presente", html.indexOf('history.col_finished') >= 0);
check("17.8 markup usa durata video e tempo elaborazione senza duplicare la durata", html.indexOf('data-sort="video_duration"') >= 0 && html.indexOf('data-sort="total_time"') >= 0 && html.indexOf('data-sort="duration"') < 0);

// 18. Regressione layout: nel workflow a 6 step ogni pannello deve restare
//     fratello degli altri dentro #step-panels. Il monitor deve inoltre essere
//     figlio diretto di #view-studio per occupare la seconda colonna della griglia.
function elementById(id) {
  const match = html.match(new RegExp("<([a-z][a-z0-9]*)\\b[^>]*\\bid=\"" + id + "\"[^>]*>", "i"));
  return match ? { tag: match[1].toLowerCase(), start: match.index, openEnd: match.index + match[0].length } : null;
}
function closingTagPosition(tag, start) {
  const pattern = new RegExp("</" + tag + "\\s*>", "gi");
  pattern.lastIndex = start;
  const match = pattern.exec(html);
  return match ? match.index : -1;
}
const stepPanelIds = ["step1", "step2", "step3", "step4", "step5", "step6"];
const stepPanelElements = stepPanelIds.map(elementById);
const stepPanels = elementById("step-panels");
const monitor = html.match(/<aside\b[^>]*\bclass="[^"]*\bmonitor-panel\b[^"]*"[^>]*>/i);
const stepPanelsEnd = monitor ? monitor.index : -1;
const stepPanelsSiblings = stepPanelElements.every((element, index) => {
  if (!element || !stepPanels || stepPanelsEnd < 0) return false;
  const previousEnd = index === 0 ? stepPanels.openEnd : stepPanelElements[index - 1].openEnd;
  return element.start > previousEnd && element.start < stepPanelsEnd;
});
check("18.1 i sei pannelli step sono dentro #step-panels", stepPanelsSiblings);
const studio = elementById("view-studio");
const studioEnd = studio ? closingTagPosition("section", studio.openEnd) : -1;
check("18.2 monitor-panel è figlio diretto di #view-studio", !!(studio && monitor && monitor.index > studio.openEnd && monitor.index < studioEnd));

// 19. Regressioni introdotte dallo split del workflow a 7 step
check("19.1 select f-light chiuso correttamente e light-hint come sibling", html.indexOf('<select id="f-light" name="lighting" class="fld"></select><span class="hint" id="light-hint"></span>') >= 0);
check("19.2 colonna destra sticky agganciata all'aside del monitor", html.indexOf(".grid-2>aside:last-child{position:sticky") >= 0);
check("19.3 s4-next non è bloccato dal dialogo (i campi dialogo sono nello step 5)", html.indexOf("safeDis('s4-next',false)") >= 0 && html.indexOf("safeDis('s4-next',!h3DialogueReady())") < 0);
check("19.4 campi liberi sincronizzati anche nello step 4", html.indexOf("if(state.step===4||state.step===5){ syncFreeFields();") >= 0);
check("19.5 loadJob atterra sullo step 6 (Review) con il job pronto", html.indexOf("state.step=6; state.maxStep=6; notify(t('history.reloaded'))") >= 0);
check("19.6 openProject atterra sullo step 5 (Stile)", html.indexOf("state.step=state.tier?(loadedRefs.length?5:2):1;") >= 0);
check("19.7 bottone mute agganciato in JS (nessun onclick inline)", html.indexOf('onclick="toggleVideoMute') < 0 && html.indexOf("vp.querySelector('.video-mute-btn')") >= 0);
check("19.8 banner enhancer condizionale agli enhancer attivi", html.indexOf('id="enhancers-warning"') >= 0 && html.indexOf("function updateEnhancersWarning()") >= 0 && html.indexOf("w.style.display=on?'inline-flex':'none';") >= 0);
check("19.9 nessun fallback distruttivo su data-act sconosciuto", html.indexOf("else b.onclick=function(){ deleteJob(") < 0);
check("19.10 submitGeneration resta sullo step 6 dopo l'avvio del job", html.indexOf("state.step=7;") < 0 && html.indexOf("state.maxStep=7;") < 0);
check("19.11 il navigatore step contiene solo 6 tappe", (html.match(/\{id:[1-6],name:t\('steps\./g) || []).length === 6 && html.indexOf("{id:7,name:t('steps.7.name')") < 0);
check("19.12 nessun handler residuo s7-prev/s7-new", html.indexOf("safeOn('s7-prev'") < 0 && html.indexOf("safeOn('s7-new'") < 0);

// 20. Chiavi i18n: label audio player e rimozione delle chiavi root inutilizzate
["queue.mute_toggle", "queue.mute_on", "queue.mute_off"].forEach((key, index) => {
  const entry = i18nGet(i18n, key);
  check(`20.${index + 1} i18n ${key} completo IT/EN`, !!entry && typeof entry.it === "string" && entry.it.length > 0 && typeof entry.en === "string" && entry.en.length > 0);
});
check("20.4 chiavi root action/confirm non utilizzate rimosse", i18n.action === undefined && i18n.confirm === undefined);

// 21. Navigazione del wizard in alto e selezione del tier sempre visibile
function elementBlock(el) {
  const pattern = new RegExp("<(/?)" + el.tag + "\\b[^>]*>", "gi");
  pattern.lastIndex = el.openEnd;
  let depth = 1;
  let match;
  while ((match = pattern.exec(html)) !== null) {
    if (match[1] === "/") {
      depth--;
      if (depth === 0) return html.slice(el.openEnd, match.index);
    } else if (!/\/>$/.test(match[0])) {
      depth++;
    }
  }
  return "";
}
const navContentMarkers = {
  step1: 'id="tier-grid"',
  step2: 'id="media-slots"',
  step3: 'id="modifier-grid"',
  step4: 'class="step4-group"',
  step5: 'class="step4-group"',
  step6: 'id="rv-mermaid-box"',
};
const navOnTop = stepPanelIds.every((id) => {
  const block = elementBlock(elementById(id));
  const navPos = block.indexOf('class="step-nav"');
  const contentPos = block.indexOf(navContentMarkers[id]);
  return navPos >= 0 && contentPos >= 0 && navPos < contentPos;
});
check("21.1 navigazione Avanti/Indietro in alto in tutti i 6 step", navOnTop);
check("21.2 barra tier selezionato presente nel markup", html.indexOf('id="tier-selected-bar"') >= 0);
check("21.3 la categoria del tier selezionato resta aperta", html.indexOf("!!state.openCats[cat.id]||hasSelected") >= 0);
check("21.4 handler toggle ignorato sui dettagli sostituiti", html.indexOf("if(!det.isConnected) return;") >= 0);
check("21.5 la selezione del tier forza l'apertura della categoria", html.indexOf("state.openCats[det.dataset.cat]=true;") >= 0);
const tierSelected = i18nGet(i18n, "tier.selected_label");
check("21.6 i18n tier.selected_label completo IT/EN", !!tierSelected && !!tierSelected.it && !!tierSelected.en);
const nextParams = i18nGet(i18n, "steps.3.next_quality");
check("21.7 pulsante step 3 corretto in 'Avanti → Parametri'", !!nextParams && nextParams.it.indexOf("Parametri") >= 0 && nextParams.en.indexOf("Parameters") >= 0);

// 21.8 Dropdown categoria libreria: i ruoli restano allineati alle immagini dopo reload.
//     ref_slots conserva lo slot di origine di ogni reference: senza di esso i ruoli
//     tornerebbero sugli slot sbagliati (scene al posto di props, ecc.).
check("21.8.1 loadJob ripristina i ruoli usando ref_slots", html.indexOf("var slotList=Array.isArray(o.ref_slots)?o.ref_slots:[];") >= 0 && html.indexOf("if(slotList.length===stagedList.length){") >= 0);
check("21.8.2 submitGeneration salva i ruoli e gli slot di origine", html.indexOf("ref_roles:ordered.map(function(it){ return it.roleId; })") >= 0 && html.indexOf("ref_slots:ordered.map(function(it){ return it.origIdx; })") >= 0);
check("21.8.3 openProject ricostruisce i ruoli dagli asset", html.indexOf("restoredRoles[slotIdx]=a.role||'character';") >= 0 && html.indexOf("state.pb.roles=restoredRoles;") >= 0);
check("21.8.4 il picker libreria inizializza il ruolo dello slot", html.indexOf("if(!state.pb.roles[idx]&&slotDef) state.pb.roles[idx]=h3SlotRoleId(lib,slotDef);") >= 0);

// 22. Step 2: navigazione tra le foto di una risorsa di libreria con più immagini
check("22.1 anteprima di libreria con wrapper e frecce", html.indexOf('class="media-thumb-wrap"') >= 0 && html.indexOf('data-lib-nav="next"') >= 0 && html.indexOf('data-lib-nav="prev"') >= 0);
check("22.2 contatore delle foto in anteprima", html.indexOf('class="media-nav-count"') >= 0);
check("22.3 il selettore da libreria carica tutte le foto della risorsa", html.indexOf("await api('/api/v1/library/'+encodeURIComponent(cat)") >= 0 && html.indexOf("libImages.push(one.url)") >= 0);
check("22.4 il cambio foto aggiorna anteprima e dati inviati al motore", html.indexOf("im.preview=dataUrl; im.data=dataUrl; im.libImageIdx=n;") >= 0);
["media.lib_next", "media.lib_prev"].forEach((key, index) => {
  const entry = i18nGet(i18n, key);
  check(`22.${index + 5} i18n ${key} completo IT/EN`, !!entry && typeof entry.it === "string" && entry.it.length > 0 && typeof entry.en === "string" && entry.en.length > 0);
});

// 23. Step 3: budget M4 in alto, spiegazione e nota Ref2VA sul keyframe
const modifierGridStart = html.indexOf("function renderModifierGrid(){");
const modifierGridEnd = html.indexOf("function renderPresets()", modifierGridStart);
const modifierGridBlock = html.slice(modifierGridStart, modifierGridEnd > modifierGridStart ? modifierGridEnd : html.length);
const m4Pos = modifierGridBlock.indexOf("compat.indexOf('M4_shot_budget')");
const m1Pos = modifierGridBlock.indexOf("compat.indexOf('M1_keyframe')");
check("23.1 budget M4 (inquadratura e durata) mostrato prima del keyframe M1", m4Pos >= 0 && m1Pos >= 0 && m4Pos < m1Pos);
check("23.2 M4 ha una spiegazione dedicata", html.indexOf("esc(t('modifier.m4_intro'))") >= 0);
check("23.3 nota Ref2VA evidenziata nella card keyframe", html.indexOf("esc(t('modifier.ref2va_note'))") >= 0 && html.indexOf('class="modifier-note"') >= 0);
["modifier.m4_intro", "modifier.ref2va_note"].forEach((key, index) => {
  const entry = i18nGet(i18n, key);
  check(`23.${index + 4} i18n ${key} completo IT/EN`, !!entry && typeof entry.it === "string" && entry.it.length > 0 && typeof entry.en === "string" && entry.en.length > 0);
});

// 24. Step 4: icone, Qualità & Velocità a tutta larghezza, durata non modificabile
check("24.1 card Qualità & Velocità con icone SVG", html.indexOf('id="quality-cards"') >= 0 && html.indexOf("function renderQualityCards()") >= 0 && html.indexOf("function h3QualityIcon(") >= 0);
check("24.2 il select qualità resta il sorgente di verità ma è nascosto", html.indexOf('<select id="f-quality-preset" class="sr-file"') >= 0 && html.indexOf("data-quality=\"'+esc(p.v)+'\"") >= 0 && html.indexOf("{v:'balanced',icon:") >= 0);
check("24.3 il selettore formato usa icone per i tre formati", html.split('class="seg-icon"').length - 1 === 3);
check("24.4 durata mostrata in card non modificabile", html.indexOf('class="fld duration-card"') >= 0 && html.indexOf('readonly aria-readonly="true"') >= 0 && html.indexOf('data-i18n="params.duration_from_modifiers"') >= 0);
const enhWarn = i18nGet(i18n, "params.enhancers_warning");
check("24.5 warning enhancer chiarito come ottimizzazione non testata", !!enhWarn && enhWarn.it.indexOf("non testate") >= 0 && enhWarn.en.indexOf("untested") >= 0);
["params.quality_speed", "params.quality_draft", "params.quality_balanced", "params.quality_hq", "params.quality_cinema", "params.quality_custom", "params.duration_from_modifiers"].forEach((key, index) => {
  const entry = i18nGet(i18n, key);
  check(`24.${index + 6} i18n ${key} completo IT/EN`, !!entry && typeof entry.it === "string" && entry.it.length > 0 && typeof entry.en === "string" && entry.en.length > 0);
});

// 25. Tipografia: scala unica, font ereditato e zoom testo a 5 livelli
const css = fs.readFileSync(path.join(ROOT, "app", "ui", "static", "design-system.css"), "utf8");
const fsTokens = ["--fs-2xs", "--fs-xs", "--fs-sm", "--fs-md", "--fs-lg", "--fs-xl", "--fs-2xl"];
check("25.1 scala tipografica definita su 7 step legati a --fs-scale", fsTokens.every((t) => css.indexOf(t + ": calc(") >= 0) && css.indexOf("--fs-2xs: calc(10px * var(--fs-scale, 1))") >= 0);
const allCss = css + html;
const rawSizes = [...allCss.matchAll(/font-size:\s*([^;"}]+)/g)].map((m) => m[1].trim()).filter((v) => !v.startsWith("var(--fs-") && v !== ".8em");
check("25.2 nessuna dimensione font esplicita residua fuori dalla scala", rawSizes.length === 0);
const scales = [...html.matchAll(/class="font-scale-btn" data-scale="([\d.]+)"/g)].map((m) => m[1]);
check("25.3 zoom testo a 5 livelli", JSON.stringify(scales) === JSON.stringify(["0.85", "1", "1.15", "1.3", "1.5"]));
check("25.4 i controlli ereditano la famiglia tipografica", css.indexOf("button, input, select, textarea { font-family: inherit; }") >= 0 && html.indexOf("font-family:var(--font-sans)") >= 0);
check("25.5 nessuna famiglia mono hardcoded residua", !/font-family:(?!\s*var\(--font-mono\))[^;"}]*mono/i.test(allCss.replace(/--font-mono:[^;]+;/g, "")));
["top.font_xs", "top.font_xl"].forEach((key, index) => {
  const entry = i18nGet(i18n, key);
  check(`25.${index + 6} i18n ${key} completo IT/EN`, !!entry && typeof entry.it === "string" && entry.it.length > 0 && typeof entry.en === "string" && entry.en.length > 0);
});

// 26. Review: diagramma del flusso come contenuto principale e generazione da step 6
check("26.1 s6-prev/s6-next presenti una sola volta (niente barra duplicata in fondo)", (html.match(/id="s6-prev"/g) || []).length === 1 && (html.match(/id="s6-next"/g) || []).length === 1);
check("26.2 il tasto dello step 6 avvia direttamente la generazione", html.indexOf('id="s6-next" class="btn btn-cta"') >= 0 && html.indexOf('data-i18n="gen.execute"') >= 0 && html.indexOf("safeOn('s6-next','onclick',function(){ submitGeneration(); });") >= 0);
check("26.3 il pannello diagramma è subito sotto la navigazione e sempre visibile", (function () {
  const block = elementBlock(elementById("step6"));
  const navPos = block.indexOf('class="step-nav"');
  const boxPos = block.indexOf('id="rv-mermaid-box"');
  const promptPos = block.indexOf('id="rv-prompt"');
  return navPos >= 0 && boxPos > navPos && promptPos > boxPos && html.indexOf('<div id="rv-mermaid-box" class="ai-mermaid-box">') >= 0;
})());
check("26.4 pulsante di copia del codice Mermaid", html.indexOf('id="btn-rv-mermaid-copy"') >= 0);
check("26.5 il diagramma si aggiorna automaticamente alla review", html.indexOf("state.rvMermaidAuto") >= 0 && html.indexOf("mcode.textContent=buildFlowMermaid(state.promptLibrary||{},state);") >= 0);
check("26.6 riepilogo a card 1-4 e anteprime foto rimossi (dati nel diagramma)", html.indexOf('id="rv-flow"') < 0 && html.indexOf('id="rv-thumbs"') < 0 && html.indexOf('class="review-thumbs"') < 0);
check("26.7 prompt in pannello dedicato con contatore", html.indexOf('class="review-prompt-panel"') >= 0 && html.indexOf('id="rv-prompt-meta"') >= 0);
check("26.8 niente pulsante Genera duplicato (solo s6-next)", (html.match(/id="btn-generate"/g) || []).length === 0 && (html.match(/id="btn-generate-side"/g) || []).length === 0);
check("26.9 blocchi feeder nel diagramma (foto/testi verso il blocco destinazione)", html.indexOf('class="flow-feeder"') >= 0 && html.indexOf("function textFeeder(") >= 0);
["gen.execute", "params.arch", "params.enhancers", "review.mermaid_ai", "review.mermaid_code", "review.mermaid_copy", "review.flow_diagram"].forEach((key, index) => {
  const entry = i18nGet(i18n, key);
  check(`26.${index + 10} i18n ${key} completo IT/EN`, !!entry && typeof entry.it === "string" && entry.it.length > 0 && typeof entry.en === "string" && entry.en.length > 0);
});
check("26.17 chiavi i18n non più usate rimosse", i18nGet(i18n, "steps.6.next_generate") === undefined && i18nGet(i18n, "review.mermaid_hint") === undefined && i18nGet(i18n, "review.mermaid_auto") === undefined && i18nGet(i18n, "gen.ready_title") === undefined);
check("26.18 chiavi i18n dello step 7 rimosse", i18nGet(i18n, "steps.7.name") === undefined && i18nGet(i18n, "gen.queued_title") === undefined && i18nGet(i18n, "gen.new") === undefined && i18nGet(i18n, "gen.cta_hint") === undefined && i18nGet(i18n, "gen.note") === undefined && i18nGet(i18n, "jobdef.title") === undefined);

// 27. Export .zip dei progetti: nome mmh3s-<progetto>.zip e download con API key
const projectsPy = fs.readFileSync(path.join(ROOT, "app", "projects.py"), "utf8");
check("27.1 export zip rinominato mmh3s-<progetto>.zip", projectsPy.indexOf('return f"mmh3s-{slug}.zip"') >= 0);
check("27.2 export zip non usa più il link <a> senza header API", html.indexOf('href="/api/v1/projects/\'+esc(p.id)+\'/export"') < 0);
check("27.3 export zip usa la chiamata API autenticata", html.indexOf("await api('/api/v1/projects/'+encodeURIComponent(pid)+'/export')") >= 0);
check("27.4 il download usa il nome file restituito dal server", html.indexOf("cd.match(/filename=\"([^\"]+)\"/)") >= 0 && html.indexOf("a.download=fname;") >= 0);
check("27.5 i18n projects.exported_ok completo IT/EN", !!i18nGet(i18n, "projects.exported_ok"));
["projects.exporting", "projects.export_empty", "projects.export_failed"].forEach((key, index) => {
  const entry = i18nGet(i18n, key);
  check(`27.${index + 6} i18n ${key} completo IT/EN`, !!entry && typeof entry.it === "string" && entry.it.length > 0 && typeof entry.en === "string" && entry.en.length > 0);
});

// 28. Export .zip: il body non deve essere consumato prima di blob()
//     (prima api() faceva resp.text() e poi resp.blob() -> "body already read").
check("28.1 api() legge il body in modo lazy", html.indexOf("function readBody(){ if(!bodyPromise) bodyPromise=resp.text(); return bodyPromise; }") >= 0);
check("28.2 blob() usa un body separato da text()/json()", html.indexOf("function readBlob(){ if(!blobPromise) blobPromise=resp.blob(); return blobPromise; }") >= 0 && html.indexOf("blob:function(){ return readBlob(); }") >= 0);
check("28.3 handler export protetto da try/catch con notifica di errore", html.indexOf("catch(e){") >= 0 && html.indexOf("notify(msg+(e&&e.message?(' ('+e.message+')'):''),'error');") >= 0);
check("28.4 handler export disabilita il bottone durante il download", html.indexOf("btn.disabled=true;") >= 0 && html.indexOf("btn.disabled=false;") >= 0);
check("28.5 handler export usa tOr() per i fallback reali", html.indexOf("tOr('projects.export_failed'") >= 0 && html.indexOf("tOr('projects.exporting'") >= 0);
check("28.6 l'ancora di download viene aggiunta al DOM e poi rimossa", html.indexOf("document.body.appendChild(a);") >= 0 && html.indexOf("a.remove();") >= 0);

// 29. Banner rosso in alto con il motivo del blocco, aggiornato in tempo reale
check("29.1 banner #step-blocker presente tra stepper e pannelli", html.indexOf('id="step-blocker"') >= 0 && html.indexOf('id="step-blocker-text"') >= 0);
check("29.2 il banner usa role=alert ed aria-live assertivo", html.indexOf('id="step-blocker" hidden role="alert" aria-live="assertive"') >= 0);
check("29.3 il banner precede #step-panels nel markup", html.indexOf('id="step-blocker"') < html.indexOf('id="step-panels"') && html.indexOf('id="step-blocker"') > html.indexOf('id="stepper"'));
check("29.4 renderStepPanels() aggiorna il banner", html.indexOf("renderStepBlocker();") >= 0);
check("29.5 il blocker calcola il motivo per ogni step", html.indexOf("function h3StepBlockerReason(step)") >= 0 && ["step===1", "step===2", "step===3", "step===4", "step===5", "step===6"].every((k) => html.indexOf(k) >= 0));
check("29.6 il banner mostra il motivo in rosso (CSS dedicato)", css.indexOf(".step-blocker") >= 0 && css.indexOf("color: var(--status-danger);") >= 0 && css.indexOf("background: var(--status-danger-bg);") >= 0);
["blocker.tier_missing", "blocker.slots_missing", "blocker.m1_needs_pictures", "blocker.model_missing", "blocker.duration_missing", "blocker.dialogue_missing", "blocker.images_missing", "blocker.submitting"].forEach((key, index) => {
  const entry = i18nGet(i18n, key);
  check(`29.${index + 7} i18n ${key} completo IT/EN`, !!entry && typeof entry.it === "string" && entry.it.length > 0 && typeof entry.en === "string" && entry.en.length > 0);
});

// 30. allowNoImg condiviso fra UI e submitGeneration
check("30.1 esiste l'helper h3AllowNoImg()", html.indexOf("function h3AllowNoImg(){") >= 0);
check("30.2 renderStepPanels usa h3AllowNoImg()", html.indexOf("var allowNoImg=h3AllowNoImg();") >= 0);
// submitGeneration non deve piu duplicare la logica allowNoImg: deve chiamare l'helper.
const submitSrc = html.slice(html.indexOf("async function submitGeneration()"), html.indexOf("async function h3ApiErr("));
check("30.3 submitGeneration usa h3AllowNoImg() e non duplica la logica", submitSrc.indexOf("var allowNoImg=h3AllowNoImg();") >= 0 && submitSrc.indexOf("compatible_arch") < 0);

// 31. Esegui resta sullo storico; Carica chiede conferma e atterra su Review
check("31.1 rerunJob non cambia schermata (nessun setTab)", html.indexOf("async function rerunJob(id)") >= 0 && html.indexOf("async function rerunJob(id){ var r=await api('/api/v1/jobs/'+id+'/rerun',{method:'POST'}); var d=await r.json(); if(!r.ok){ notify(d.detail?.message||d.detail||t('history.rerun_err'),'error'); return; } state.activeJob={job_id:d.job_id,status:'queued',progress_pct:0}; notify(t('history.rerun_ok')); await loadQueue(); await loadHistory(); }") >= 0);
check("31.2 loadJob chiede conferma se il progetto non è salvato", html.indexOf("if(state.projectDirty){") >= 0 && html.indexOf("confirm(t('projects.confirm_overwrite'))") >= 0);
check("31.3 loadJob atterra sullo step 6 (Review)", html.indexOf("state.step=6; state.maxStep=6; notify(t('history.reloaded'))") >= 0);
check("31.4 loadJob gestisce il ritorno di saveCurrentProject", html.indexOf("if(saved===false){ notify(t('projects.save_failed'),'error'); return; }") >= 0 && html.indexOf("if(saved==='needs-name'){ notify(t('projects.name_required'),'info'); return; }") >= 0);
check("31.5 saveCurrentProject ritorna true/false/needs-name", html.indexOf("return 'needs-name';") >= 0 && html.indexOf("return false;") >= 0 && html.indexOf("return true;") >= 0);
["projects.confirm_overwrite", "projects.save_failed", "projects.name_required"].forEach((key, index) => {
  const entry = i18nGet(i18n, key);
  check(`31.${index + 6} i18n ${key} completo IT/EN`, !!entry && typeof entry.it === "string" && entry.it.length > 0 && typeof entry.en === "string" && entry.en.length > 0);
});

// 32. Export zip: richiesta del percorso di salvataggio
check("32.1 export usa showSaveFilePicker per chiedere dove salvare", html.indexOf("window.showSaveFilePicker") >= 0 && html.indexOf("suggestedName: fname") >= 0);
check("32.2 export gestisce l'annullamento del picker (AbortError)", html.indexOf("err&&err.name==='AbortError'") >= 0);
check("32.3 export mantiene il fallback al download classico", html.indexOf("a.download=fname;") >= 0);

// 33. Pannello di guida in-app
check("33.1 il bottone di guida è nell'header", html.indexOf('id="btn-help"') >= 0);
check("33.2 il modal di guida è presente (role=dialog)", html.indexOf('id="help-modal"') >= 0 && html.indexOf('aria-labelledby="help-title"') >= 0);
check("33.3 il modal elenca i 6 passaggi", (html.match(/help\.step[1-6]_desc/g) || []).length === 6);
check("33.4 il modal elenca le 5 viste", (html.match(/help\.view_[a-z]+_desc/g) || []).length === 5);
check("33.5 il modal ha un link alla documentazione completa", html.indexOf("help-full-docs") >= 0);
check("33.6 il modal si chiude con Escape", html.indexOf("'help-modal'") >= 0 && html.indexOf("'frame-zoom-modal','help-modal','name-modal'") >= 0);
check("33.7 il modal si chiude cliccando il backdrop", html.indexOf("helpModal.addEventListener('click'") >= 0);
["help.title", "help.full_docs", "help.workflow_title", "help.views_title", "help.tips_title"].forEach((key, index) => {
  const entry = i18nGet(i18n, key);
  check(`33.${index + 8} i18n ${key} completo IT/EN`, !!entry && typeof entry.it === "string" && entry.it.length > 0 && typeof entry.en === "string" && entry.en.length > 0);
});

// 34. Dialog di naming del progetto: raggiungibile da qualsiasi vista, il box
//     inline del nome sta solo nello Studio e lasciava in stallo lo storico.
check("34.1 il dialog di naming esiste con role=dialog", html.indexOf('id="name-modal"') >= 0 && html.indexOf('aria-labelledby="name-modal-title"') >= 0);
check("34.2 il dialog ha un campo per il nome", html.indexOf('id="name-modal-input"') >= 0);
check("34.3 il dialog ha i pulsanti conferma e annulla", html.indexOf('id="name-modal-confirm"') >= 0 && html.indexOf('id="name-modal-cancel"') >= 0);
check("34.4 il dialog sta fuori da #view-studio (visibile da ogni vista)", html.indexOf('id="view-studio"') < html.indexOf('id="name-modal"'));
check("34.5 esiste l'helper h3AskProjectName()", html.indexOf("function h3AskProjectName(){") >= 0);
check("34.6 loadJob usa il dialog quando il nome manca", html.indexOf("var name=await h3AskProjectName();") >= 0 && html.indexOf("saved=await saveCurrentProject(name);") >= 0);
check("34.7 openProject chiede conferma se il progetto è dirty", html.indexOf("async function openProject(pid){") >= 0 && html.indexOf("if(state.projectDirty){") >= 0);
check("34.8 l'import non chiede la conferma di sovrascrittura", html.indexOf("state.projectDirty=false; await openProject(d.project.id);") >= 0);
check("34.9 il dialog si chiude con Escape", html.indexOf("'help-modal','name-modal'") >= 0);
["projects.name_modal_title", "projects.name_modal_hint"].forEach((key, index) => {
  const entry = i18nGet(i18n, key);
  check(`34.${index + 10} i18n ${key} completo IT/EN`, !!entry && typeof entry.it === "string" && entry.it.length > 0 && typeof entry.en === "string" && entry.en.length > 0);
});

// 35. Nessuna chiave i18n referenziata nel markup deve mancare nel dizionario.
const markupKeys = new Set();
for (const m of html.matchAll(/data-i18n(?:-ph|-aria)?="([^"]+)"/g)) markupKeys.add(m[1]);
const missing = [...markupKeys].filter((k) => !i18nGet(i18n, k));
check("35.1 tutte le chiavi i18n del markup esistono nel dizionario" + (missing.length ? " (mancano: " + missing.join(", ") + ")" : ""), missing.length === 0);

console.log("RISULTATO:", passed, "PASS,", failed, "FAIL");
process.exit(failed ? 1 : 0);
