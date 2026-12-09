# UI/UX Design System & Architectural Standard (2026) — Full Edition (Dark & Light · IT & EN)
> **Target:** Desktop / Web Apps, Local AI Studios, Data/Telemetria, Editor & Engineering Tools
> **Estetica:** *Cyber-Editorial Precision* — Struttura strumentale pulita, bordi nitidi `1px`, griglia `8pt`, supporto nativo **Doppio Tema (`dark` / `light`)** e **Doppia Lingua (`it` / `en`)**.
> **Destinatario:** LLM / Coding Agent (specifica prescrittiva per implementazione e refactoring UI).

---

## 1. Filosofia e Regole Fondamentali
1. **Gerarchia strumentale:** Il cyberpunk produttivo privilegia leggibilità, contrasto e ordine spatiale rispetto a decorazioni superflue. Gli accenti neon/saturi identificano solo stato attivo, focus e CTA primaria.
2. **Parità Dark / Light:** Entrambi i temi sono progettati con variabili semantiche dedicate e contrasto verificato (`>= 4.5:1` sul testo normale). Mai invertire ciecamente i colori o lasciare overlay scuri/chiari che perdono contrasto sull'altro tema.
3. **Bilinguismo nativo (`it` / `en`):** Tutte le etichette, intestazioni, tooltip, stati vuoti, messaggi di errore, `aria-label` e formattazioni (`Intl`) dipendono dalla lingua attiva salvata in `localStorage`.
4. **Progressive disclosure:** Mostra subito i controlli essenziali; sposta opzioni avanzate, log dettagliati e configurazioni in sezioni collassabili, tab dedicate o modali.
5. **Un solo fuoco primario per schermata:** Una sola CTA primaria per vista; azioni secondarie, ghost e distruttive hanno gerarchia distinta.
6. **Feedback deterministico:** Ogni azione mostra stato intermedio (`hover`, `active`, `loading/progress`, `toast/badge`), gestione esplicita degli errori e stati vuoti orientati all'azione.

---

## 2. Design Tokens (Dark & Light)

Definisci sempre tutte le variabili in `:root` / `[data-theme="dark"]` e `[data-theme="light"]`. **Divieto assoluto** di hex hardcoded nei componenti o nei disegni `<canvas>` (leggere sempre tramite `getComputedStyle`).

```css
:root,
[data-theme="dark"] {
  color-scheme: dark;

  /* Surfaces */
  --bg-canvas: #090b10;
  --bg-surface-1: #0f131c;
  --bg-surface-2: #161b28;
  --bg-surface-3: #1e2536;
  --bg-glass: rgba(15, 19, 28, 0.84);
  --bg-media-badge: rgba(9, 11, 16, 0.80);

  /* Borders & Focus */
  --border-subtle: rgba(148, 163, 184, 0.12);
  --border-default: rgba(148, 163, 184, 0.22);
  --border-focus: #38bdf8;
  --border-glow: rgba(56, 189, 248, 0.22);

  /* Typography */
  --text-primary: #f1f5f9;
  --text-secondary: #94a3b8;
  --text-muted: #64748b;
  --text-on-accent: #ffffff;
  --text-on-media: #f8fafc;

  /* Accents */
  --accent-primary: #6366f1;
  --accent-primary-hover: #818cf8;
  --accent-cyan: #06b6d4;
  --accent-magenta: #ec4899;
  --accent-grad: linear-gradient(135deg, #6366f1 0%, #06b6d4 100%);

  /* Semantic Status */
  --status-success: #10b981;
  --status-success-bg: rgba(16, 185, 129, 0.14);
  --status-warning: #f59e0b;
  --status-warning-bg: rgba(245, 158, 11, 0.14);
  --status-danger: #ef4444;
  --status-danger-bg: rgba(239, 68, 68, 0.14);
  --status-info: #38bdf8;
  --status-info-bg: rgba(56, 189, 248, 0.14);

  /* Charts & Editors */
  --chart-series-1: #818cf8;
  --chart-series-2: #10b981;
  --chart-series-3: #06b6d4;
  --chart-area-1: rgba(129, 140, 248, 0.16);
  --chart-area-2: rgba(16, 185, 129, 0.12);
  --chart-grid: rgba(148, 163, 184, 0.13);
  --editor-gutter-bg: #0c1018;
  --editor-line-active: rgba(99, 102, 241, 0.10);

  /* Elevation & Spacing */
  --radius-sm: 6px;
  --radius-md: 10px;
  --radius-lg: 14px;
  --radius-pill: 9999px;
  --control-h: 36px;
  --cta-h: 46px;
  --shadow-card: 0 6px 22px -6px rgba(0, 0, 0, 0.55);
  --shadow-glow: 0 0 22px -4px rgba(99, 102, 241, 0.45);
  --font-sans: "Inter", "Segoe UI", system-ui, -apple-system, sans-serif;
  --font-mono: "JetBrains Mono", "Fira Code", ui-monospace, monospace;
}

[data-theme="light"] {
  color-scheme: light;

  /* Surfaces */
  --bg-canvas: #f4f6fa;
  --bg-surface-1: #ffffff;
  --bg-surface-2: #eef2f7;
  --bg-surface-3: #e2e8f0;
  --bg-glass: rgba(255, 255, 255, 0.88);
  --bg-media-badge: rgba(15, 23, 42, 0.80);

  /* Borders & Focus */
  --border-subtle: rgba(15, 23, 42, 0.08);
  --border-default: rgba(15, 23, 42, 0.16);
  --border-focus: #0891b2;
  --border-glow: rgba(8, 145, 178, 0.18);

  /* Typography */
  --text-primary: #0f172a;
  --text-secondary: #475569;
  --text-muted: #64748b;
  --text-on-accent: #ffffff;
  --text-on-media: #f8fafc;

  /* Accents */
  --accent-primary: #4f46e5;
  --accent-primary-hover: #4338ca;
  --accent-cyan: #0891b2;
  --accent-magenta: #db2777;
  --accent-grad: linear-gradient(135deg, #4f46e5 0%, #0891b2 100%);

  /* Semantic Status */
  --status-success: #059669;
  --status-success-bg: rgba(5, 150, 105, 0.11);
  --status-warning: #d97706;
  --status-warning-bg: rgba(217, 119, 6, 0.12);
  --status-danger: #dc2626;
  --status-danger-bg: rgba(220, 38, 38, 0.11);
  --status-info: #0284c7;
  --status-info-bg: rgba(2, 132, 199, 0.11);

  /* Charts & Editors */
  --chart-series-1: #4f46e5;
  --chart-series-2: #059669;
  --chart-series-3: #0891b2;
  --chart-area-1: rgba(79, 70, 229, 0.12);
  --chart-area-2: rgba(5, 150, 105, 0.10);
  --chart-grid: rgba(15, 23, 42, 0.09);
  --editor-gutter-bg: #f8fafc;
  --editor-line-active: rgba(79, 70, 229, 0.07);

  /* Elevation */
  --shadow-card: 0 4px 16px -4px rgba(15, 23, 42, 0.08);
  --shadow-glow: 0 8px 20px -6px rgba(79, 70, 229, 0.32);
}

```

---

## 3. Standard Componenti Universali (Ogni Tipo di App)

### 3.1 Tabelle Dati (`Data Table`)

* **Struttura:** wrapper con `overflow-x: auto`, bordo `1px solid var(--border-subtle)`, `border-radius: var(--radius-md)`, `background: var(--bg-surface-1)`.
* **Header (`<thead>`):** sfondo `var(--bg-surface-2)`, testo `11px` uppercase `600` (`--text-secondary`), `height: 38px`. Colonne ordinabili con pulsante `<button>` accessibile (`aria-sort="ascending" | "descending" | "none"`) e indicatore direzionale.
* **Righe (`<tbody> tr`):** `height: 44px`, bordo inferiore `1px solid var(--border-subtle)`. Hover su `var(--bg-surface-2)`. Evidenziazione selezione con bordo/sfondo `var(--status-info-bg)`.
* **Allineamento & Tipografia:** ID, codici, date, numeri e durate in `--font-mono` con `font-variant-numeric: tabular-nums` e allineamento a destra per valori numerici.
* **Status Pill:** `display: inline-flex; align-items: center; gap: 6px; padding: 2px 8px; border-radius: var(--radius-pill); font-family: var(--font-mono); font-size: 11px; font-weight: 600;` con colori semantici (`success`, `warning`, `danger`, `info`).
* **Azioni riga:** raggruppate a destra (`gap: 6px`), pulsanti compatti (`28px–32px`) con `aria-label` esplicito (es. *"Riesegui job #00421"* / *"Rerun job #00421"*).

### 3.2 Grafici e Telemetria (`Charts & Sparklines`)

* **Librerie o `<canvas>` custom:** scalare sempre per `window.devicePixelRatio` e ridimensionare con `ResizeObserver` per evitare sfocature o canvas schiacciati.
* **Colori e aree:** leggere `--chart-series-1/2/3`, `--chart-area-1/2` e `--chart-grid` dal tema attivo. Usare linee da `2px` (`lineCap = "round"`, `lineJoin = "round"`) con area sfumata sottostante opzionale e punto finale evidenziato.
* **Assi, legenda e tooltip:** griglia discreta, unità di misura esplicite (`MB`, `GB`, `s`, `%`), legenda leggibile con swatch colorati e tooltip/lettura corrente con `tabular-nums` (niente salti orizzontali durante l'aggiornamento).

### 3.3 Editor di Testo, Codice e Prompt (`Code / Prompt Editor`)

* **Contenitore:** `background: var(--bg-surface-1)`, `border: 1px solid var(--border-default)`, `border-radius: var(--radius-md)`, `overflow: hidden`.
* **Toolbar superiore:** altezza `40px`, sfondo `var(--bg-surface-2)`, bordo inferiore `1px solid var(--border-subtle)`. Contiene nome file/schema a sinistra e azioni a destra (`Formatta`, `Copia`, `Valida`, `Espandi`) con altezza `28px–30px`.
* **Gutter (numeri di riga) + Area testo:** opzionale per editor strutturati/codice (`--editor-gutter-bg`, `--text-muted`, `--font-mono`). Area editabile in `--font-mono`, `13px`, `line-height: 1.55`, `tab-size: 2`, `:focus-visible` su bordo/glow, contatore caratteri/token/righe in footer o toolbar.
* **Validazione:** mostrare badge o barra di esito sintattico/strutturale (es. sezioni obbligatorie, delimitatori o JSON/YAML/prompt syntax) senza bloccare la digitazione libera.

### 3.4 Radio Button, Segmented Radio Group e Checkbox

* **Radio Button custom (`role="radio"` / `<input type="radio">`) + Segmented Group:**
* Radio singolo: cerchio `16px–18px` con bordo `1.5px solid var(--border-default)`; quando selezionato (`checked`), bordo `--accent-primary` e pallino interno `8px` in `--accent-primary` (o `--accent-cyan`).
* **Segmented Radio Group** (es. formati `9:16` / `16:9` / `1:1` o modalità): gruppo `display: inline-flex` con `role="radiogroup"`, opzioni con `role="radio"` e `aria-checked`, altezza `36px`, separatori `1px solid var(--border-default)`, stato attivo evidenziato con sfondo `--bg-surface-3` e bordo/testo `--accent-cyan` o `--accent-primary`.


* **Checkbox custom:** quadrato `16px–18px`, `border-radius: 4px`, spunta chiara su sfondo `--accent-primary` quando attivo.

### 3.5 Select, Input, Pulsanti, Modali e Toast

* **Input & Select:** altezza fissa `var(--control-h)` (`36px`), `padding: 0 12px`, `border-radius: var(--radius-sm)`, sfondo `var(--bg-surface-2)`, bordo `1px solid var(--border-default)`.
* **Pulsanti:**
* *Primary CTA:* `height: var(--cta-h)` (`46px`), `background: var(--accent-grad)`, `color: var(--text-on-accent)`, `font-weight: 700`, `box-shadow: var(--shadow-glow)`. Max 1 per vista.
* *Secondary:* `height: var(--control-h)` (`36px`), `background: var(--bg-surface-2)`, `border: 1px solid var(--border-default)`, `color: var(--text-primary)`.
* *Ghost:* `background: transparent`, `color: var(--text-secondary)`, hover `var(--bg-surface-2)`.
* *Danger:* `background: var(--status-danger-bg)`, `border: 1px solid var(--status-danger)`, `color: var(--status-danger)`.


* **Modali e Toast:** modali con overlay `rgba(0, 0, 0, 0.65)`, card `var(--bg-surface-1)` + `var(--shadow-card)`, chiusura con `Esc` e click su backdrop; toast in basso a destra con auto-dismiss `4s` per info/successo e chiusura manuale per errori.

---

## 4. Layout Master-Detail e Navigazione

* **Top Bar (`48px`):** brand + versione a sinistra, tab navigazione al centro (max 5–6 voci), telemetria compatta + toggle tema (`dark`/`light`) + toggle lingua (`IT`/`EN`) a destra.
* **Workspace Split 60/40 (`minmax(0, 7fr) minmax(0, 5fr)`):** colonna sinistra per configurazione/wizard/editor/tabelle; colonna destra (`position: sticky; top: 16px`) per risorse, avanzamento, coda e output. Collassa a `1fr` sotto `1024px`.
* **Footer (`28px`):** stato connessione/motore, contatore coda e stato job sintetico.

---

## 5. Checklist Obbligatoria Pre-Consegna (Per l'AI)

* [ ] **Doppio tema (`dark` / `light`):** entrambi i temi definiti con variabili semantiche, contrasto leggibile, `color-scheme` impostato, zero hex hardcoded nei componenti/canvas e persistenza senza flash iniziale.
* [ ] **Doppia lingua (`it` / `en`):** tutte le stringhe UI, tabelle, grafici/legende, editor, modali, toast e attributi `aria-*` sono localizzati e si aggiornano subito al cambio lingua.
* [ ] **Componenti completi:** tabelle ordinabili con status pill, grafici DPI-aware con legenda e valori `tabular-nums`, editor con toolbar/contatori, radio/segmented group e form allineati a `36px`.
* [ ] **Accessibilità & Guardrails:** navigazione da tastiera (`Tab`, `Esc`, `:focus-visible`), pulsanti disabilitati con spiegazione chiara quando mancano prerequisiti, stati vuoti utili e input sanitizzati (`escapeHtml`).
* [ ] **Nessuna regressione funzionale:** mantieni invariati flussi, API, eventi e logica di dominio esistenti.

---

## 6. Prompt Operativo da Passare all'AI

```text
Applica rigorosamente lo standard "UI/UX Design System & Architectural Standard (2026) — Full Edition (Dark & Light · IT & EN)":
1. Usa esclusivamente i Design Tokens CSS semantici per :root / [data-theme="dark"] e [data-theme="light"] (inclusi --chart-series-*, --editor-*, --status-*, --bg-media-badge), senza colori hex hardcoded nei componenti o nei canvas.
2. Implementa o completa il supporto a doppio tema (dark e light con persistenza e zero FOUC) e doppia lingua (IT ed EN su tutte le etichette, tabelle, toolbar editor, grafici, modali, toast e attributi aria-*).
3. Applica gli standard per tabelle dati (header ordinabili, status pill, tabular-nums), grafici/sparkline (DPI-aware, legenda, unità chiare), editor di testo/codice/prompt (toolbar, righe/contatori, validazione) e controlli radio/segmented/checkbox/input allineati (altezza 36px, griglia 8pt).
4. Mantieni layout Master-Detail (controlli/contenuti a sinistra, monitoraggio/anteprima sticky a destra), un'unica CTA primaria per vista, :focus-visible evidente, chiusura modali con Esc, stati vuoti informativi e sanitizzazione input.
5. Non alterare alcuna logica funzionale, payload o endpoint esistente; migliora solo struttura, usabilità, coerenza visiva, bilinguismo, bitematismo e pulizia del codice.

```

```

### Verifica coerenza e casi limite
* **Grafici e ridimensionamento dinamico:** se il contenitore di un `<canvas>` cambia larghezza durante il passaggio da layout split a colonna singola o al toggle tema, ridisegnare il grafico sull'evento `ResizeObserver` e sul cambio `data-theme` evita linee stirate o colori desincronizzati dal tema.
* **Tabelle con molte colonne su schermi medi:** senza `overflow-x: auto` sul wrapper e `white-space: nowrap` sulle celle compatte (ID, stato, data, azioni), le colonne tendono a schiacciarsi e andare a capo in modo disordinato; limitare le colonne principali a 5–7 nelle viste compatte migliora la leggibilità.
