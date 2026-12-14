/* Test idempotenza renderVideo(): senza fix, loadQueue()/WS ricreano il
   <video> a ogni chiamata -> reload continuo del player. */
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const ROOT = path.join(__dirname, "..");
const html = fs.readFileSync(path.join(ROOT, "app", "ui", "index.html"), "utf8");
const start = html.indexOf("function renderVideo(){");
const end = html.indexOf("function connectWS(){");
if (start < 0 || end < 0 || end <= start) {
  console.error("BLOCCO renderVideo NON TROVATO", { start, end });
  process.exit(1);
}

let passed = 0, failed = 0;
function check(name, cond) {
  if (cond) { passed++; console.log("[PASS]", name); }
  else { failed++; console.log("[FAIL]", name); }
}

const elements = {};
function makeEl() {
  const self = {
    innerHTML: "",
    hidden: false,
    href: "",
    get video() {
      if (self.innerHTML.indexOf("<video") < 0) return null;
      const m = self.innerHTML.match(/src="([^"]+)"/);
      const hasMuted = self.innerHTML.indexOf(" muted") >= 0;
      return {
        getAttribute: (attr) => {
          if (attr === "src") return m ? m[1] : null;
          if (attr === "muted") return hasMuted ? "" : null;
          if (attr === "autoplay") return null;
          return null;
        },
        get muted() { return hasMuted; },
        set muted(val) {},
        get autoplay() { return false; },
        set autoplay(val) {},
      };
    },
    querySelector(sel) {
      if (sel === "video") return self.video;
      if (sel === ".video-empty") return self.innerHTML.indexOf("video-empty") >= 0 ? {} : null;
      if (sel === ".video-mute-btn") {
        if (self.innerHTML.indexOf("video-mute-btn") < 0) return null;
        if (!self._muteBtn) {
          self._muteBtn = {
            textContent: "",
            attrs: {},
            closest: () => ({ querySelector: () => self.video }),
            setAttribute: (k, v) => { self._muteBtn.attrs[k] = v; },
          };
        }
        return self._muteBtn;
      }
      return null;
    },
  };
  return self;
}

const sandbox = {
  console,
  state: { activeJob: null },
  document: {
    getElementById(id) {
      if (!elements[id]) elements[id] = makeEl();
      return elements[id];
    },
  },
  t: (k) => k,
  esc: (s) => String(s).replace(/"/g, '\\"'),
};
vm.createContext(sandbox);
vm.runInContext(html.slice(start, end) + "\n", sandbox, { filename: "renderVideo.js" });
const render = sandbox.renderVideo;

// 1. Primo render con output: crea il <video>
sandbox.state.activeJob = { output_url: "/api/v1/outputs/minimax_h3/out_1.mp4" };
render();
check("1 crea il player col src corretto", elements["video-player"].innerHTML.indexOf('src="/api/v1/outputs/minimax_h3/out_1.mp4"') > 0);
const firstHtml = elements["video-player"].innerHTML;

// 2. Richiamo ripetuto (loadQueue/WS): innerHTML invariato -> nessun reload
render();
render();
render();
check("2 render ripetuto non ricrea il video (no reload)", elements["video-player"].innerHTML === firstHtml);

// 3. URL diverso: aggiorna
sandbox.state.activeJob = { output_url: "/api/v1/outputs/minimax_h3/out_2.mp4" };
render();
check("3 nuovo output_url aggiorna il src", elements["video-player"].innerHTML.indexOf("out_2.mp4") > 0);

// 4. Senza job attivo: placeholder stabile
sandbox.state.activeJob = null;
render();
check("4 mostra placeholder nessun video", elements["video-player"].innerHTML.indexOf("video-empty") >= 0 && elements["download-btn"].hidden === true);
const emptyHtml = elements["video-player"].innerHTML;
render();
check("4b placeholder non riscritto a ogni ciclo", elements["video-player"].innerHTML === emptyHtml);

// 5. Video creato ha muted=true e non autoplay
check("5 video creato ha muted=true", firstHtml.indexOf(" muted") >= 0);
check("5b video creato non ha autoplay", firstHtml.indexOf("autoplay") < 0);

// 6. Toggle mute cambia lo stato
const vmuted = { muted: true };
const muteBtn = {
  closest: () => ({ querySelector: () => vmuted }),
  textContent: "",
  setAttribute: () => {},
};
sandbox.toggleVideoMute(muteBtn);
check("6 toggle mute disattiva audio", vmuted.muted === false);
sandbox.toggleVideoMute(muteBtn);
check("6b toggle mute riattiva audio", vmuted.muted === true);

// 7. Il bottone mute è agganciato in JS (nessun handler inline nel markup)
sandbox.state.activeJob = { output_url: "/api/v1/outputs/minimax_h3/out_2.mp4" };
render();
const muteBtnEl = elements["video-player"].querySelector(".video-mute-btn");
const muteHtml = elements["video-player"].innerHTML;
check("7 bottone mute presente nel markup", !!muteBtnEl && firstHtml.indexOf("video-mute-btn") >= 0);
check("7b bottone mute agganciato programmaticamente", !!muteBtnEl && typeof muteBtnEl.onclick === "function");
check("7c nessun handler inline onclick sul bottone mute", html.indexOf('onclick="toggleVideoMute') < 0);
check("7d label del bottone mute localizzata", muteHtml.indexOf('aria-label="queue.mute_toggle"') >= 0);

console.log("RISULTATO:", passed, "PASS,", failed, "FAIL");
process.exit(failed ? 1 : 0);