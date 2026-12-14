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

console.log("RISULTATO:", passed, "PASS,", failed, "FAIL");
process.exit(failed ? 1 : 0);
