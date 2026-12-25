# Roadmap — Prossime Implementazioni

Questo documento raccoglie le prossime evoluzioni pianificate per **MiniMax H3 Studio** in ordine di priorità.

---

## 1. Integrazione LLM Vision & Prompt Director (Endpoint OpenAI-compatible / OpenAPI)

> **Realizzato** (opzionale, disattivato per impostazione predefinita): si abilita con «Attiva AIMODE» in Configurazione. Vedi l'assistente AI in [architettura](ARCHITECTURE.md) e nell'[API](API.md). Il codice è in `app/ai_client.py` e negli endpoint `/api/v1/ai/*` di `app/main.py`.

### Obiettivo
Affiancare al compositore di prompt a regole statiche (`buildComposedPrompt`) un modulo AI che descrive le **immagini di riferimento** e genera un **prompt Ref2VA** a partire da quelle descrizioni e dalle scelte dell'utente. Il compositore a regole resta disponibile e fornisce la base (`baseline_prompt`) al Prompt Director.

### Funzionalità realizzate
- **Gestione endpoint OpenAI-compatible (OpenAPI):**
  - Più provider in `config.json`, modificabili dalla UI (Base URL, API Key opzionale, Chat Model e Vision Model); il timeout (`timeout_sec`) si imposta solo in `config.json`.
  - «Testa connessione» legge i modelli dal provider e li propone nei campi modello.
- **Analisi visiva delle reference (su richiesta, con un pulsante):**
  - Il modello Vision descrive l'immagine caricata in uno slot oppure le foto di una risorsa della Libreria; la descrizione entra nel prompt.
- **Prompt Director:**
  - Invia al modello: (a) descrizioni delle reference, da Vision o dalla Libreria Risorse, (b) scena, azione, note, dialoghi, testi e titoli, (c) vincoli del Tier e modificatori, (d) prompt composto dalle regole. Riceve testo, non le immagini.
  - Le istruzioni di sistema, personalizzabili, chiedono le **6 sezioni MiniMax H3** (`subject_definitions`, `summary`, `retention_analysis`, `detailed_description`, `overall_soundscape`, `non_diegetic_music`) e il rispetto di `<Picture N>` e `<d>...</d>`. Il testo ricevuto non viene validato.
  - Il prompt resta modificabile e rigenerabile a mano nello Step 5.
- **Altre funzioni AI:** miglioramento dei singoli testi e del prompt completo, diagramma Mermaid del flusso.

---

## 2. Video Lunghi Multi-Scena con Continuità Latente & Contesto (Template Multipli)

> **Realizzato** (in attesa della prova su GPU): vedi "Durata estesa" nella [guida](USER_GUIDE.md) e in [architettura](ARCHITECTURE.md), con il template «Video lungo a scene» e il comando **Prolunga**. La continuità usa i nodi inclusi nel progetto, non quelli del workflow *Geiru/Clown*. Il testo che segue è l'analisi iniziale.

### Obiettivo
Superare il limite della singola clip da 1–15 secondi permettendo di progettare **video lunghi composti da più scene/clip collegate automaticamente in continuità**, evitando la perdita di qualità e gli scatti di movimento/audio tipici del solo riavvio da PNG (`3 · Fine`).

### Metodologia (da analisi workflow `k:\hxz4ox.json` — *Geiru Context / Clown*)
- **Vantaggio tecnico del passaggio Latente + Contesto:**
  - **Zero perdita di qualità al taglio:** non si comprime il frame finale in PNG per poi farlo ricodificare dal VAE; il segmento successivo continua direttamente nello spazio latente interno preservando colore, grana e illuminazione.
  - **Continuità di movimento e audio:** passando gli ultimi frame latenti come contesto, la clip successiva eredita inerzia, direzione del movimento e scia sonora senza "fermo immagine" alla giunzione.
- **Moduli / Custom Nodes di riferimento rilevati:**
  - `H3ClownContextExperimental` (gestione finestra contesto latente tra segmenti)
  - `GeiruLoadLatent` / `GeiruSaveLatent` (salvataggio e caricamento latenti intermedi)
  - `H3ClownChain` / `GeiruH3ContextTrimExperimental` (catena multi-clip e taglio contesto)
  - `H3ClownShotCounter` (contatore progressivo degli shot nella catena)
  - `H3ClownContextNoise` / `H3ClownKeyframe` / `GeiruKeystoneAttention` (controllo rumore, keyframe e attenzione sul contesto)
- **Flusso applicativo in Studio:**
  - Sequenziatore multi-scena in UI: l'utente definisce una lista di scene (ciascuna con proprio Tier/template, durata 5–15 s, prompt/dialogo/titoli e reference).
  - Esecuzione automatica in catena su GPU + concatenazione finale in un unico MP4 continuo.
