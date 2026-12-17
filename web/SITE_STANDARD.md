# SITE_STANDARD.md — Standard per siti statici bilingue su GitHub Pages

> **Base di verità** per progettare, creare, aggiornare e normalizzare il sito personale (`marcoand75.github.io`) e tutti i siti di progetto su GitHub Pages senza build step.
>
> **Versione**: 2.1 — **Mantenedore**: marcoand75.
> Questo file si copia (o si referenzia) in ogni nuova repository di sito. Ogni convenzione grafica o funzionale entra **prima** in questo documento, poi si applica ai siti.
>
> **Changelog**:
> - **2.1** — Tassonomia gerarchica dell'Hub in 3 macro-aree (**Sviluppo**, **Esperienza**, **Personale**), menu principale compatto a gruppi (`.nav-group` con dropdown accessibile su desktop ed espansione per sezione su mobile) e barra di sotto-navigazione tematica contestuale (`.subnav`). Aggiunto `data-section="personale"`.
> - **2.0** — Architettura *Content-Driven*: 6 archetipi di pagina differenziati per argomento, sistema di accenti contestuali (`data-section`), nuovi componenti dinamici accessibili (diagrammi SVG interattivi, roadmap/timeline, pipeline a stadi, filtri live, barre comparative, dossier), regole complete per il backlink bidirezionale Hub ↔ Progetti.
> - **1.1** — Menu mobile: etichetta "Menu" nel markup iniziale, swap solo icona, niente focus forzato in apertura.
> - **1.0** — Prima versione completa.

---

## 0. Architettura Hub & Spoke (Sito principale ↔ Siti di progetto)

L'ecosistema su `marcoand75.github.io` segue una topologia **Hub & Spoke** chiara e indipendente:

1. **Sito principale (Hub)**: `https://marcoand75.github.io/` (repo `marcoand75.github.io`).
   - È l'unico punto che rappresenta la persona, la storia evolutiva, le competenze trasversali, le aree tematiche e l'indice completo dell'ecosistema.
   - È organizzato in **3 macro-aree** oltre alla Home (`index.html`):
     - **Sviluppo** (divisa per aree tematiche): `progetti.html` (catalogo pubblico), `ia-locale.html` (AI locale & MCP), `contributi.html` (open source & fork), `progetti-riservati.html` (dossier privati).
     - **Esperienza**: `infrastruttura.html` (sistemi e reti), `stampa-3d.html` (hardware, CAD e stampa 3D).
     - **Personale**: `personale.html` (biografia tecnica, competenze trasversali, passioni e cultura).
   - Contiene collegamenti diretti verso **tutti** i siti di progetto e i repository pubblici, organizzati nella mappa dell'ecosistema (`#ecosistema`), in `#evidenza` e nel catalogo [progetti.html](progetti.html).
   - **Indipendenza**: il sito principale non carica asset o script dai siti di progetto e deve funzionare autonomamente anche se un sottosito viene rimosso o rinominato.

2. **Siti di progetto (Spoke)**: ogni progetto con documentazione/demo dedicata vive nella propria repository (es. `https://marcoand75.github.io/omnimcp/`, `.../omnimcp-studio/`, `.../Sparky-ESP32/`, `.../AiLocalVoiceServer/`, `.../jeveration-studio/`, `.../QuickLaunch/`, `.../marcoand75-llmwiki/`).
   - **Regola obbligatoria di backlink**: ogni sito di progetto deve includere un collegamento esplicito e visibile al sito principale in **due posizioni fisse**:
     1. **Nella nav**, subito dopo il brand:
        ```html
        <a href="https://marcoand75.github.io/" class="nav-link nav-hub" data-i18n="nav.hub">
          <span class="it">← Sito principale</span><span class="en">← Main site</span>
        </a>
        ```
     2. **Nel footer**, prima della licenza, in una riga o pillola dedicata:
        ```html
        <a href="https://marcoand75.github.io/" class="pill">← marcoand75.github.io</a>
        ```
   - **Isolamento dello storage**: ogni sito usa un proprio prefisso per `localStorage` (`marco_` sull'hub, `<progetto>_` sui sottositi, es. `sparky_theme`, `sparky_lang`) perché `marcoand75.github.io` condivide la stessa origine tra tutti i repository GitHub Pages.

---

## 1. I tre scenari di lavoro

| Scenario | Situazione | Come procedere |
|---|---|---|
| **A. Vergine** | Nuovo sito di progetto o nuova sezione | Parti dalla struttura minima (§2), copia i token CSS (§3), scegli l'archetipo di pagina adatto al contenuto (§4), implementa nav (§6) e componenti (§7). |
| **B. Fuori norma** | Sito esistente senza questo standard | Audit con checklist (§13), poi normalizza un'area per commit: struttura → backlink & nav → lingua → componenti per contenuto → immagini → SEO → tracking. |
| **C. Parzialmente conforme** | Sito con parte delle regole | Colma i gap. Se una soluzione di presentazione introdotta su un sito migliora lo standard, aggiorna **prima** `SITE_STANDARD.md`, poi propaga agli altri siti. |

---

## 2. Struttura file standard

```
/
├── index.html            home / hub (obbligatoria)
├── <pagine>.html         una pagina = un file alla radice, nomi ASCII minuscoli con trattini
├── 404.html              pagina non trovata (obbligatoria)
├── robots.txt
├── sitemap.xml
├── site.config.json      configurazione (nome, url, analytics GTM/GA4)
├── SITE_STANDARD.md      questo file (copiato o referenziato)
├── README.md             documentazione repo
└── assets/
    ├── style.css         design system v2.0 (token + tema + accenti + componenti)
    ├── site.js           nav mobile, i18n, tema, filtri, tab, diagrammi, contatori, reveal, lightbox
    ├── i18n.js           dizionario IT/EN per chrome (nav, titoli, controlli, footer)
    ├── theme-init.js     applicazione sincrona tema prima del render (nel <head>)
    ├── favicon.svg
    └── img/              immagini ottimizzate (nomi ASCII, max 800px / ≤120KB, vedi §9)
```

### 2.1 `site.config.json`

```json
{
  "site": { "name": "nome-sito", "url": "https://marcoand75.github.io/" },
  "analytics": { "gtm": "GTM-XXXXXXXXXX", "ga4": "G-XXXXXXXXXX" }
}
```

Gli ID analytics vivono qui come riferimento documentale; nello snippet HTML (§11) si usa solo il container GTM. Nessun build step: i file pubblicati sono i file sorgente.

---

## 3. Stile grafico & Design System v2.0

### 3.1 Token CSS obbligatori (Dark default + Light `[data-theme="light"]`)

Tutto il sistema cromatico vive esclusivamente nei token di `:root` e `[data-theme="light"]`. **È vietato inserire colori esadecimali fissi nelle regole dei componenti** (unica eccezione: sfondo `#050810` per schermi AMOLED/OLED con PNG trasparenti).

```css
:root {
  color-scheme: dark;
  /* Superfici */
  --bg: #0a0810;        --bg-2: #0f0c18;
  --surface: #15121f;   --surface-2: #1c1829;   --surface-3: #241f35;
  /* Bordi */
  --line: #272136;      --line-2: #332b4a;      --line-3: #413760;
  /* Tipografia */
  --text: #ece9f5;      --text-2: #bdb6d0;      --text-dim: #8b81a3;      --faint: #5c5478;
  /* Accenti primari e secondari */
  --accent: #ffa940;    --accent-dim: #d98a1f;  --accent-ink: #1c1206;
  --accent-soft: rgba(255,169,64,.11);          --accent-glow: rgba(255,169,64,.28);
  --teal: #37d4a0;      --teal-soft: rgba(55,212,160,.12);
  --cyan: #38bdf8;      --cyan-soft: rgba(56,189,248,.12);
  --violet: #a78bfa;    --violet-soft: rgba(167,139,250,.12);
  --amber: #ffcf3f;     --amber-soft: rgba(255,207,63,.12);
  --red: #ff5a45;       --red-soft: rgba(255,90,69,.12);
  /* Geometria e font */
  --radius: 14px;       --radius-sm: 10px;      --radius-lg: 24px;
  --shadow: 0 2px 4px rgba(0,0,0,.4), 0 12px 40px rgba(0,0,0,.32);
  --shadow-sm: 0 1px 3px rgba(0,0,0,.35);
  --font: "Segoe UI Variable Text", "Segoe UI", system-ui, -apple-system, Arial, sans-serif;
  --mono: "Cascadia Mono", "JetBrains Mono", ui-monospace, Consolas, monospace;
  --max: 1200px;
}

[data-theme="light"] {
  color-scheme: light;
  --bg: #f7f5fb;        --bg-2: #f0ecf7;
  --surface: #ffffff;   --surface-2: #f5f2fa;   --surface-3: #ece7f5;
  --line: #ddd6ea;      --line-2: #cbc3dd;      --line-3: #b6adcd;
  --text: #16112a;      --text-2: #3a3352;      --text-dim: #5e5678;      --faint: #8a82a2;
  --accent: #c2410c;    --accent-dim: #9a3412;  --accent-ink: #fff8f0;
  --accent-soft: rgba(194,65,12,.09);           --accent-glow: rgba(194,65,12,.20);
  --teal: #0d9488;      --teal-soft: rgba(13,148,136,.10);
  --cyan: #0284c7;      --cyan-soft: rgba(2,132,199,.10);
  --violet: #6d28d9;    --violet-soft: rgba(109,40,217,.10);
  --amber: #d97706;     --amber-soft: rgba(217,119,6,.10);
  --red: #dc2626;       --red-soft: rgba(220,38,38,.10);
  --shadow: 0 2px 6px rgba(13,21,32,.07), 0 12px 32px rgba(13,21,32,.08);
  --shadow-sm: 0 1px 2px rgba(13,21,32,.06);
}
```

### 3.2 Identità cromatica contestuale per sezione/progetto (`data-section`)

Per evitare siti e pagine tutti uguali mantenendo un design system coeso, ogni pagina o progetto dichiara sul tag `<body>` (o `<main>`) un attributo `data-section` che modula l'accento secondario del gradiente hero, gli indicatori attivi e l'alone ambientale:

| `data-section` | Ambito consigliato | Accento primario | Accento secondario / Gradiente titolo |
|---|---|---|---|
| `hub` *(default)* | Home personale, overview generale | `--accent` (Ambra) | `--teal` (Smeraldo) |
| `projects` | Cataloghi repository, release, app desktop | `--accent` (Ambra) | `--cyan` (Ciano tecnico) |
| `ai` | AI locale, LLM, ComfyUI, computer vision | `--teal` (Smeraldo) | `--cyan` (Ciano AI) |
| `hardware` | Stampa 3D, ESP32, elettronica, CAD, Arduino | `--accent` (Ambra) | `--amber` (Oro caldo) |
| `infra` | Sistemi, reti, firewall, AD, database, VPN | `--cyan` (Ciano) | `--teal` (Smeraldo) |
| `dossier` | Progetti riservati, case study, NDA | `--violet` (Viola) | `--accent` (Ambra) |
| `contrib` | Fork, open source, SDK, upstream/downstream | `--teal` (Smeraldo) | `--violet` (Viola) |
| `personale` | Profilo personale, competenze, passioni e cultura | `--accent` (Ambra) | `--violet` (Viola) |

> **Regola di contrasto**: qualunque `--section-accent` personalizzato deve mantenere contrasto minimo **4.5:1** per testo/icone su `--surface` e `--bg` in entrambi i temi (scuro e chiaro).

### 3.3 Tipografia, spaziature e atmosfera

- **Scala tipografica**: `body` `16px/1.65 var(--font)`; `h1` `clamp(34px, 5.5vw, 60px)` con `letter-spacing: -.035em`; `h2` `clamp(22px, 3.2vw, 32px)`; metadati tecnici, badge di versione, codici dossier e metriche tabellari in `var(--mono)` con `font-variant-numeric: tabular-nums`.
- **Contenitore**: `.wrap { max-width: var(--max); margin: 0 auto; padding: 0 24px; }` (`16px` ≤560px).
- **Ritmo verticale**: `section { padding: 52px 0; }` (`38px 0` ≤600px); Hero `padding: 76px 0 56px` (`36px 0 28px` ≤900px).
- **Sfondo architettonico**: mesh radiale morbida (`body::before`) + micro-griglia a punti mascherata radialmente (`body::after`).
- **Frame Hero**: `.hero-face-frame` incornicia avatar o visualizzazioni con bordo gradiente sottile e alone radiale, evitando bande nere artificiali attorno a immagini con sfondo chiaro.

---

## 4. Archetipi di pagina — Regola *Content-First*

**Regola fondamentale**: non tutte le pagine devono avere lo stesso layout. Prima di scrivere l'HTML, scegli l'archetipo in base alla natura del contenuto da raccontare:

| Archetipo | Quando usarlo | Componenti distintivi | Esempio sull'Hub |
|---|---|---|---|
| **1. Hub & Ecosystem** | Home del sito principale o overview di una suite multi-modulo | Hero + contatori live + **Mappa interattiva SVG dell'ecosistema** + **Timeline evolutiva** + griglia filtrabile + progetti in evidenza | `index.html` |
| **2. Catalogo Filtrabile** | Elenco di più repository, tool, rilasci o moduli | **Barra filtri interattiva** (`[data-filter-group]`) con conteggio live + **Release Roadmap** cronologica + card con badge sito/repo + galleria uniforme (`.shot-wide` per infografiche) | `progetti.html` |
| **3. Pipeline & Stack Tecnico** | Progetti AI, flussi di elaborazione dati, SDK, API | **Switch interattivo di pipeline** (Input → Engine → Output) + **Diagramma SVG di flusso/architettura** + card tecniche + galleria esempi | `ia-locale.html` |
| **4. Evoluzione & Comparazione Hardware** | Prototipi fisici, stampanti 3D, robot ESP32, revisioni firmware | **Roadmap evolutiva a tappe** (con badge anno/stadio) + **Grafico comparativo a barre proporzionali** (dimensioni, volumi, prestazioni) + distinzione prototipi/prodotti | `stampa-3d.html` |
| **5. Topologia & Livelli di Sistema** | Reti, infrastruttura, architetture client-server, sicurezza | **Mappa topologica SVG cliccabile** sincronizzata con i **Tab di dominio** + **Flusso end-to-end a stadi** | `infrastruttura.html` |
| **6. Dossier & Case Study** | Lavori riservati, consulenze anonime, post-mortem | **Schede Dossier** con codice identificativo monospace (`PRJ-01`), tag riservatezza, schema *Contesto → Architettura → Stack* + **Processo numerato** (`.process`) | `progetti-riservati.html` |
| **7. Upstream / Fork & Contributi** | Fork GitHub, patch upstream, librerie derivate | **Diagramma visivo di diramazione (Upstream → Fork)** + target hardware/OS + confronto diretto tra repo originale e fork | `contributi.html` |

> **Applicazione ai siti di progetto**: anche un sito di progetto (`Sparky-ESP32`, `AiLocalVoiceServer`, `Jeveration Studio`, ecc.) applica questi archetipi alle proprie pagine interne (es. *Home* = Hub/Pipeline, *Hardware/Device* = Evoluzione & Comparazione, *API/Architettura* = Topologia & Tab, *Roadmap/Changelog* = Timeline).

---

## 5. Doppia lingua (IT/EN)

### 5.1 Contenuto di pagina e diagrammi

Ogni testo visibile porta la coppia `.it`/`.en`; il CSS mostra solo la lingua attiva:

```html
<p><span class="it">Testo italiano.</span><span class="en">English text.</span></p>
```

- `<html lang="it">` nel sorgente: l'italiano è leggibile anche senza JS.
- Nei **diagrammi SVG**, evita testo statico monolingua se descrive concetti traducibili: usa `<text>` con `<tspan class="it">…</tspan><tspan class="en">…</tspan>` oppure etichette HTML sovrapposte/collegate e termini tecnici universali (`ESP32-S3`, `ONNX`, `OpenVPN`, `CUDA`).
- Mai testo italiano privo di controparte inglese (inclusi badge, chip, didascalie, titoli di step e codici stato).

### 5.2 Chrome (nav, titoli, footer): dizionario `assets/i18n.js`

- `data-i18n="chiave"` (testo), `data-i18n-title="chiave"` (`<title>`), `data-i18n-description="chiave"` (`meta description`), `data-i18n-attr="attr:chiave"`.
- `applyLang()` sincronizza `<html lang>`, meta OG/Twitter, salva in `localStorage` (`<prefisso>lang`) ed emette `<prefisso>:languagechange`.

---

## 6. Navigazione (Header) & Sotto-navigazione tematica — Desktop e Mobile

Quando un sito supera 5–6 pagine, la navbar superiore resta snella (**max 5–6 voci primarie**) raggruppando le sottopagine per macro-area tramite `.nav-group` e affiancando una barra contestuale `.subnav` nelle pagine interne della stessa area.

### 6.1 Markup standard (Navbar a gruppi + Subnav contestuale)

```html
<a class="skip-link" href="#main-content" data-i18n="nav.skip">Vai al contenuto</a>
<header class="top" id="site-header">
  <nav class="nav wrap" aria-label="Navigazione principale" data-i18n-attr="aria-label:nav.label">
    <a href="index.html" class="brand" aria-label="nome — home">
      <span class="brand-mark" aria-hidden="true"><span class="dot"></span></span>
      <span class="brand-name">marco<span class="accent">and75</span></span>
    </a>
    <button id="menuToggle" class="menu-toggle" type="button"
            aria-controls="navLinks" aria-expanded="false"
            aria-label="Apri il menu" title="Apri il menu" hidden>
      <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 7h16M4 12h16M4 17h16"/></svg>
      <span class="menu-label">Menu</span>
    </button>
    <div id="navLinks" class="nav-links">
      <!-- Sui siti di progetto, prima voce obbligatoria: Sito principale (https://marcoand75.github.io/) -->
      <a href="index.html" class="nav-link active" aria-current="page" data-i18n="nav.home">Home</a>
      <div class="nav-group" data-nav-group>
        <a href="progetti.html" class="nav-link nav-group-link" data-i18n="nav.dev">Sviluppo</a>
        <button class="nav-drop-btn" type="button" aria-expanded="false" aria-label="Apri sottovoci">▾</button>
        <div class="nav-dropdown" role="menu">
          <a href="progetti.html" class="nav-sublink" role="menuitem">Catalogo progetti</a>
          ...
        </div>
      </div>
      ...
    </div>
    <div class="nav-actions">
      <button id="langBtn" class="ctrl-btn lang-btn" type="button" hidden>...</button>
      <button id="themeBtn" class="ctrl-btn theme-btn" type="button" hidden>...</button>
    </div>
  </nav>
</header>
```

Nelle pagine interne di una macro-area (es. *Sviluppo* o *Esperienza*), subito all'inizio di `<main>` si colloca la barra `.subnav` che mostra l'etichetta della macro-area e le pillole delle aree tematiche sorelle (scrollabile orizzontalmente su mobile con target ≥ 44px).

### 6.2 Regole obbligatorie Mobile & Touch

1. **Bottone "Menu" visibile ed etichettato nel markup iniziale** (`svg` + `<span class="menu-label">Menu</span>`), mai generato dopo il tap.
2. **Brand visibile su smartphone** fino a 350px; target tattile ≥ 44×44px su bottone menu, link drawer, dropdown, pillole `.subnav`, tab e controlli lightbox.
3. **Drawer mobile solido e scrollabile**: sfondo opaco (`var(--bg-2)`), raggruppamento visivo delle macro-aree con le relative sottovoci sempre accessibili, `max-height: calc(100dvh - 72px); overflow-y: auto;`, chiusura su click link, `Esc`, click esterno e resize desktop (`≥981px`). Nessun focus forzato all'apertura.
4. **Barra di avanzamento lettura** (`.scroll-progress`) e pulsante flottante **Torna su** (`.back-to-top`, safe-area aware).
5. **Fallback No-JS**: `html:not(.js) .nav-links` e `.nav-dropdown` restano espansi e navigabili.

---

## 7. Catalogo Componenti Dinamici & Visuali

Tutti i componenti funzionano in **progressive enhancement**: senza JavaScript il contenuto resta completamente leggibile e navigabile.

### 7.1 Diagrammi SVG nativi & interattivi (`.diagram-box`)
- Contenitore con cornice tecnica, griglia sottile opzionale, titolo bilingue e legenda (`.diagram-legend`).
- Gli SVG usano `viewBox`, `role="img"`, `aria-labelledby`, colori esclusivamente tramite variabili CSS (`var(--surface)`, `var(--line-2)`, `var(--accent)`, `var(--teal)`, `var(--cyan)`, `var(--text)`).
- I nodi cliccabili (`data-tab-target="..."` o `<a href="...">`) devono essere focusabili (`tabindex="0"` / `<button>` / `<a>`) e avere hover/focus visibile.

### 7.2 Filtri live client-side (`[data-filter-group]`)
- Pulsanti pillola con `aria-pressed="true|false"` e `data-filter="valore"`.
- Elementi filtrabili con `data-tags="ai,live,python"`: i non corrispondenti ricevono `[hidden]`.
- Contatore risultati live con `aria-live="polite"`.

### 7.3 Roadmap e Timeline temporali (`.roadmap`, `.timeline`)
- **`.roadmap`**: griglia o flusso cronologico di milestone (anno/fase, badge stato `Released` / `Prototype` / `Active`, descrizione sintetica, link).
- **`.timeline`**: linea verticale con nodi luminosi per raccontare l'evoluzione nel tempo senza caricare la pagina.

### 7.4 Pipeline interattive a stadi (`.pipeline`, `.pipeline-tabs`)
- Selettore di scenario (es. *Generazione Immagini* / *Visione YOLOX* / *LLM & Voce*) che aggiorna gli stadi *Input → Elaborazione → Runtime → Output* con dati reali dell'architettura.

### 7.5 Barre comparative / Scale visive (`.scale-chart`)
- Barre proporzionali CSS con valore numerico `tabular-nums`, unità e nota esplicativa (usate per volumi di stampa, risparmio token, prestazioni).

### 7.6 Card & Dossier (`.card`, `.dossier-card`)
- Ordine interno uniforme: `h3` → `p` → `chips` / `rows` → `shot` (opzionale) → `cta` allineata in basso (`margin-top: auto`).
- Per lavori riservati o case study: `.dossier-card` con intestazione monospace (`.dossier-id`), indicatore stato e separazione chiara tra contesto e stack.

### 7.7 Tab, Gallerie, Lightbox & Contatori
- **Tab** (`[data-tabs]`): su mobile (`≤680px`) scorrono in orizzontale su una singola riga (`scroll-snap-type: x proximity`) con centratura automatica della scheda attiva. Navigazione da tastiera (`←` / `→` / `Home` / `End`).
- **Gallerie** (`.gallery`, `.gallery.g2`, `.shot-wide`): miniature `4:3` uniformi; infografiche panoramiche con `.shot-wide` (`16:9` full-width). PNG con trasparenze su schermi scuri usano `.dark-screen`.
- **Lightbox**: zoom 1:1 opzionale, navigazione `←`/`→`/`Esc`, trap del focus, gesture swipe mobile e barra controlli inferiore dedicata sotto i 640px.
- **Contatori** (`[data-stat]`): il valore reale è sempre scritto nell'HTML; l'animazione parte all'ingresso nel viewport.

---

## 8. Accessibilità (Checklist WCAG AA)

- Skip-link `#main-content` visibile al focus.
- Attributo `lang` aggiornato su `<html>` allo switch lingua.
- Contrasto AA verificato in Dark e Light theme (testo, bottoni, badge, SVG).
- `:focus-visible` ben visibile su link, pulsanti, nodi interattivi SVG, tab e immagini zoomabili.
- Stati ARIA completi: `aria-expanded`, `aria-controls`, `aria-current="page"`, `aria-pressed` (filtri/tema), `tablist`/`tab`/`tabpanel`, `aria-live="polite"`.
- `@media (prefers-reduced-motion: reduce)` disattiva tutte le transizioni, animazioni e spotlight.

---

## 9. Immagini — Pipeline standard

1. **Nomi**: descrittivi, ASCII, minuscoli con trattini (`sticker-networking-router.jpg`).
2. **Dimensioni**: lato massimo **800 px** per card/avatar/sticker (fino a ~1280 px solo per infografiche o screenshot UI densi di testo).
3. **Peso**: target ≤ **120 KB** (JPEG q80-82 progressivo o WebP q72-82).
4. **Alt & Caption**: `alt` descrittivi del contenuto visivo; `figcaption` bilingui informativi.
5. **Schermi scuri**: PNG trasparenti (es. UI AMOLED) vanno sempre marcati con `.dark-screen` affinché restino leggibili in tema chiaro.

---

## 10. SEO & Metadati

Nel `<head>` di ogni pagina: `charset`, `viewport`, `title` (`data-i18n-title`), `meta description` (`data-i18n-description`), `favicon.svg`, `canonical`, Open Graph (`og:type`, `og:site_name`, `og:locale`, `og:title`, `og:description`, `og:url`) e Twitter Card (`summary`).
- Home: JSON-LD `Person` (o `SoftwareApplication` sui siti di progetto) con `sameAs` e URL canonico.
- `sitemap.xml` aggiornato a ogni rilascio (`lastmod`); `robots.txt` con `Allow: /` e `Sitemap:`.

---

## 11. Tracking — GTM + GA4

Snippet asincrono unico nel `<head>` **dopo** `theme-init.js` e **prima** di `style.css`, usando l'ID di `site.config.json`:

```html
<!-- Google Tag Manager (GTM-XXXXXXXXXX) + Analytics 4 (G-XXXXXXXXXX) -->
<script>
  window.dataLayer = window.dataLayer || [];
  window.dataLayer.push({ 'gtm.start': new Date().getTime(), event: 'gtm.js' });
</script>
<script async src="https://www.googletagmanager.com/gtm.js?id=GTM-XXXXXXXXXX"></script>
```

- Mai caricare GTM + `gtag.js` separato per evitare doppi conteggi.
- Dichiarazione trasparente nel footer (IT/EN): *"Sito statico bilingue. Analytics GA4/GTM con IP anonimizzato."*

---

## 12. Checklist di verifica prima del commit

1. **Server locale**: `py -m http.server 8765 --directory .` (i moduli ES richiedono HTTP).
2. **Audit statico**: zero mojibake, zero `&` nudi nel testo, zero tag HTML sbilanciati, parità chiavi `IT === EN` in `assets/i18n.js`, tutti gli `src`/`href` risolti, `node --check` su ogni file JS.
3. **Verifica Browser (Desktop `1440×900` + Mobile `375×812`, Dark + Light, IT + EN)**:
   - Console e PageErrors a **zero**;
   - Tutte le `main img` caricate (`naturalWidth > 0`);
   - Zero overflow orizzontale (`scrollWidth === innerWidth`);
   - Menu mobile (apertura, chiusura link/Esc/click fuori, scrolling su viewport bassi);
   - Filtri live, tab, pipeline interattive, nodi diagrammi cliccabili, contatori e lightbox funzionanti;
   - Ispezione visiva degli screenshot.
4. **Git & Live**: commit convenzionali (`feat:`, `fix:`, `perf:`, `docs:`), push su `main` e verifica HTTP `200` su tutte le pagine e asset live.

---

*Fine dello standard v2.0. Ogni sito dell'ecosistema `marcoand75` condivide radici, accessibilità e riconoscibilità, differenziando la messa in scena in base al contenuto reale.*
