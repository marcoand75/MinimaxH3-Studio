# Roadmap — Prossime Implementazioni

Questo documento raccoglie le prossime evoluzioni pianificate per **MiniMax H3 Studio** in ordine di priorità.

---

## 1. Integrazione LLM Vision & Prompt Director (Endpoint OpenAI-compatible / OpenAPI)

### Obiettivo
Affiancare (e potenziare) l'attuale compositore di prompt a regole statiche (`buildComposedPrompt`) con un modulo AI capace di **vedere le immagini di riferimento**, comprendere le intenzioni composte dell'utente e generare un **prompt Ref2VA ottimizzato** sui contenuti reali.

### Funzionalità previste
- **Gestione endpoint OpenAI-compatible (OpenAPI):**
  - Configurazione persistente in `config.json` / UI (Base URL, API Key opzionale, Modello Vision/Chat, Timeout) compatibile con provider locali (Ollama, LM Studio, vLLM, llama.cpp server) e cloud (OpenAI, OpenRouter, ecc.).
  - Test connessione e selezione rapida del modello disponibile.
- **Analisi visiva automatica delle reference:**
  - Invio delle immagini caricate nello Step 2 (o prese dalla Libreria Risorse) al modello Vision per estrarre descrizioni fedeli di volto, abbigliamento, pose, oggetti, materiali, ambientazione, illuminazione e palette cromatica.
- **Prompt Director (sintesi intelligente):**
  - Combina: (a) descrizioni reali estratte dalle immagini, (b) descrizioni salvate nella Libreria Risorse, (c) note/azioni/dialoghi/titolazioni dell'utente, (d) vincoli del Tier e dei modificatori `M1`–`M4`.
  - Produce automaticamente le **6 sezioni obbligatorie MiniMax H3** (`subject_definitions`, `summary`, `retention_analysis`, `detailed_description`, `overall_soundscape`, `non_diegetic_music`) rispettando `<Picture N>`, `<d>...</d>` e i tag espressivi (`<chuckle>`, `<sighs>`, `<whisper>`, ecc.).
  - L'utente mantiene sempre la possibilità di modificare o rigenerare manualmente il prompt nello Step 4.

---

## 2. Video Lunghi Multi-Scena con Continuità Latente & Contesto (Template Multipli)

> **Realizzato** (in attesa della prova su GPU): vedi "Durata estesa" nella [guida](USER_GUIDE.md) e in [architettura](ARCHITECTURE.md). La continuità usa i nodi inclusi nel progetto, non quelli del workflow *Geiru/Clown*. Il testo che segue è l'analisi iniziale.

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
