# Guida utente

Guida operativa completa a MiniMax H3 Studio & API Server. Per l'installazione
vedi [`docs/INSTALLER.md`](INSTALLER.md); per l'architettura
[`docs/ARCHITECTURE.md`](ARCHITECTURE.md); per gli endpoint
[`docs/API.md`](API.md).

## 1. Primo avvio

1. Installa con il pacchetto portable o l'installer (sezione 2-4 di
   `docs/INSTALLER.md`). Il setup:

   - rileva la libreria modelli su `M:` e precompila i 5 slot;
   - crea l'ambiente isolato e installa le dipendenze;
   - (opzionale) installa il motore Mini-ComfyUI.

2. Avvia con `start.bat` (o dal gruppo Start / desktop).
3. Si apre la **finestra dell'applicazione** (splash con il logo e barra di
   avanzamento, poi il menu **Inizia** / **Gestione Avatar / Oggetti** /
   **Configura / Gestisci**):
   - **Inizia** → Studio, flusso guidato in 6 passaggi;
   - **Gestione Avatar / Oggetti** → libreria immagini riutilizzabili;
   - **Configura / Gestisci** → pannelli motore, modelli e setup.
   - se il setup ha trovato tutti i modelli → si parte dallo Studio;
   - altrimenti → **Setup Wizard** (tab arancione in alto).

   Se `pywebview` non è disponibile nell'ambiente, `start.bat` effettua il
   fallback automatico al browser di sistema su `http://127.0.0.1:8000`
   (con scelta porta: se 8000 è occupato viene usata una porta casuale libera,
   salvata in `runtime\last_port.txt`).

## 2. Setup Wizard (se compare)

Mostra lo stato dei 5 file modello. Per ogni slot:

- **✓ verde**: file trovato e validato (header safetensors/GGUF letto);
- **✗ rosso**: file mancante → usare **Sfoglia...** (file-picker
  server-side su qualsiasi disco) oppure **Scarica / Riprendi** (download con
  resume se è noto l'URL sorgente).

Premi **Completa Setup & Avvia Motore**: il server genera
`extra_model_paths.yaml`, aggancia i file al motore e avvia Mini-ComfyUI
(primo avvio: diversi minuti).

## 3. Dashboard

Barra superiore: stato motore (pallino colorato), **VRAM** usata/totale,
**RAM**, **job in coda**. Polling ogni 3 s + eventi WebSocket real-time.

## 4. Tab Studio & API — flusso guidato a 6 step

Lo Studio e' organizzato come procedura guidata con indicatore orizzontale in
alto. Ogni passo ha un banner rosso che spiega in tempo reale perché non si può
avanzare (tier mancante, slot obbligatori non compilati, modello assente, …).

1. **Tipo lavoro** — scegli il tier (Soggetto+Ambiente, Multi-soggetto, Avatar, …): ogni tier definisce quanti slot immagine servono e come vengono usati nel prompt;
2. **Immagini** — carica le reference dalla Libreria e assegna a ogni slot un ruolo (Personaggio, Scena, Oggetto, …); il selettore "Da Libreria" è filtrato sulla categoria del ruolo;
3. **Modificatori** — M1 keyframe (primo/ultimo fotogramma), M2 modalità ambiente, M3 reference video/audio (max 3 + 3), M4 durata (preset 5/10/15 s, durata libera o durata originale in Character Swap) e numero di inquadrature;
4. **Parametri** — modello (Standard/Fast/Ultra), qualità (draft/full/turbo), formato, durata, megapixel, seed;
5. **Stile** — camera, luce, musica, stile visuale e testo parlato (`<d>`);
6. **Review e conferma** — diagramma del flusso (fan-in delle reference), prompt composto e pulsante **Esegui generazione**; il job va in coda e il monitoraggio appare a destra.

I passaggi completati restano cliccabili: puoi cambiare ruoli o parametri senza
ricominciare. Le guide dettagliate per ciascuna vista sono in
[`docs/guide/`](guide/index.md) con screenshot.

### Assistente AI (opzionale)

L'assistente AI è **disattivato per impostazione predefinita**. Si attiva in
Configurazione con «Attiva AIMODE» e richiede un provider OpenAI-compatible
(Ollama in locale, OpenAI, LM Studio, vLLM) con un Chat Model e, per la
descrizione delle immagini, un Vision Model.

Quando è attivo compaiono questi pulsanti:

| Dove | Pulsante | Cosa fa |
| --- | --- | --- |
| Libreria | **✨ Descrivi da foto (Vision)** | descrive **ogni foto** della risorsa; il badge **AI ✓** segnala le foto descritte |
| Libreria | **✨ Migliora** | riscrive la descrizione dell'item in modo più preciso |
| Studio, slot | **✨ Descrivi** | descrive la foto caricata dal disco e la inserisce nel prompt |
| Studio, prompt | **🤖 Componi con AI** | ricompone il prompt da scena, azione, setting e descrizioni |
| Studio, prompt | **✨ Migliora prompt** | migliora il prompt già composto mantenendo le 6 sezioni, i tag `<Picture N>` e il dialogo `<d>…</d>` |
| Studio, campi | **✨ Migliora** (azione/dialogo/extra) | migliora quei singoli campi |

Tutte le chiamate ricevono il **contesto completo** della scena — uso scena,
camera, luci, stile, musica, azione, dialogo, testo sovrapposto, titoli e le
descrizioni di ogni immagine con il suo ruolo — così i testi generati non
contraddicono i contenuti che verranno effettivamente prodotti.

Le descrizioni sono salvate **per singola foto**: passando alla seconda foto di
un item con le frecce ‹ ›, lo slot continua a usare la descrizione della foto
selezionata.

I prompt di sistema sono personalizzabili in Configurazione; «Ripristina
default prompt» li riporta alle istruzioni correnti dell'applicazione.

### Storico job

Il tab **Storico** elenca tutti i job (stato, data, durata, modello, numero immagini) con azioni:

- **Ricarica**: riporta prompt, parametri e immagini nello Studio e atterra sul
  passo **Review e conferma**; se il progetto corrente ha modifiche non salvate
  chiede se salvarlo prima di procedere;
- **Esegui**: riesegue il job creandone uno nuovo in coda, restando sulla
  schermata storico;
- **Dettagli / Anteprima / MP4**: ispeziona il job, guarda il video, scaricalo;
- **×**: elimina il job.

Al riavvio del server i job rimasti `queued`/`running` vengono marcati `interrupted`.

### Parametri consigliati (8 GB VRAM)

| Scenario | Megapixels | Steps | Turbo LoRA | Durata |
| --- | --- | --- | --- | --- |
| Prova rapida | 0.3 | 8 | on | 2-3 s |
| Default | 0.4 | 8 | on | 5-10 s |
| Massima qualità | 0.98 | 20 | off | 5 s |
| 9 reference | 0.4 | 8 | on | 5 s |

## 5. Tab Motore & VRAM

- **Regole di generazione**: text encoder su CPU, attention backend (SageAttention), reserve VRAM (0.9 GB), resize reference + max megapixel, CFG 1.0 (fisso). **Salva regole e riavvia motore** applica le modifiche. Dettagli in [`RULES.md`](RULES.md).
- **Start / Stop (Free 100%) / Restart**: ciclo di vita del processo ComfyUI.
- **Unload Models**: `POST /free` scarica i pesi dalla VRAM senza riavviare.
- **Preload Models**: carica i pesi in anticipo.
- **Console Output**: log del motore in tempo reale.

## 6. Tab Modelli & Percorsi

- Un pannello per slot con percorso, formato rilevato, esito validazione e
  modalità di link (`registry` = staging con symlink, `direct` = cartella
  sorgente registrata in `extra_model_paths.yaml`).
- Modifica il percorso (o **Sfoglia...**), premi **Applica**: il file viene
  validato e ricollegato a caldo. I `.gguf` commutano automaticamente i loader
  su `UnetLoaderGGUF`/`CLIPLoaderGGUF`.
- **Verifica Integrità File**: rivalida tutti gli header.
- Directory di sistema (temp, output), porta server e API Key: modificabili e
  salvate in `config.json`.

## 7. Tab Setup Wizard & Download

- Barre di avanzamento per i download dei modelli mancanti (resume, velocità,
  ETA, retry automatico).
- **Scarica Tutti i File Mancanti** / **Scarica / Riprendi** per slot.

## 8. Uso come API (senza UI)

```bash
# stato motore
curl http://127.0.0.1:8000/api/v1/engine/status

# job asincrono
curl -X POST http://127.0.0.1:8000/api/v1/generate \
  -H "Content-Type: application/json" \
  -d '{"prompt":"cinematic shot of <Picture 1>","ref_images":[{"local_path":"M:\\refs\\person.png"}]}'

# job sincrono (ritorna il payload, o stream MP4 con Accept)
curl -X POST http://127.0.0.1:8000/api/v1/generate/sync \
  -H "Content-Type: application/json" -H "Accept: video/mp4" \
  -d '{"prompt":"shot","ref_images":[{"local_path":"M:\\refs\\person.png"}]}' --output out.mp4

# liberare VRAM
curl -X POST http://127.0.0.1:8000/api/v1/models/unload
```

Contratto completo: [`docs/API.md`](API.md).

## 9. Sicurezza in LAN

- Il server è pensato per LAN privata (`0.0.0.0:8000`).
- Imposta una **API Key** (tab Modelli & Percorsi): tutte le chiamate REST
  richiedono l'header `X-API-Key`. Il WebSocket eventi non è autenticato.
- Il motore ComfyUI resta su `127.0.0.1:8188`, mai esposto.


## Character Swap (Viggle Remake GGUF) — Guida rapida

1. **Step 1 (Modalità):** scegli il tier **Character Swap (Viggle Remake)**.
2. **Step 2 (Media):**
   - Carica il **Video Sorgente (`<Video 1>`)** in `.mp4` / `.mov` / `.webm` (durata minima **3.75 s / 90 frame** a 24 fps; il sistema calcola automaticamente i frame validi secondo la regola $17n+5$: `90, 107, 124, ...`).
   - Carica la foto **Persona da sostituire (`ref_1`, obbligatoria)** e, se utili, **Accessori / Outfit (`ref_2`)** e **Ambiente (`ref_3`)**.
   - Se salvi il progetto, anche il video sorgente allegato viene salvato in `data/projects/<id>/assets/` e riprodotto cliccando sull'icona **🎬 Video** nei dettagli dello Storico.
3. **Step 3 (Modificatori · M4):** scegli la durata: preset 5/10/15 s, **Durata originale del video** (lunghezza del sorgente arrotondata per difetto a `17n+5`, max 345 frame ≈ 14,38 s) oppure **durata personalizzata** (min 3,75 s, max lunghezza del sorgente), arrotondata alla griglia `17n+5`.
4. **Step 4 (Parametri):** regola `frames` ($17n+5 \ge 90$), `short_edge` (`480` default 8 GB VRAM), `pins` (`""` per foto di riferimento generiche, `"0"` se `ref_1` ricalca il frame 0) e l'eventuale descrizione breve della *Persona da sostituire nel video*.
5. **Step 5 (Prompt):** il compositore e **Componi con AI** generano automaticamente il prompt a 6 sezioni con `[video editing + character replacement]`, `<Video 1>`, `<Picture 1>` e `<Subject 1>`.

## Post-Processing Globale (Upscale 2x & RIFE · Pass 2 Dual-Output)

- Disponibile globalmente nello **Step 4** per tutti i flussi (`Ref2VA`, `FL2VA`, `Character Swap`) e on-demand dallo **Storico**:
  - **Upscale Fast 2x:** `RealESRGAN_x2plus.pth` (~64 MB, 8 GB VRAM safe, nessun requisito Triton).
  - **Interpolazione RIFE:** `rife49.pth` tramite `ComfyUI-Frame-Interpolation` (`48 fps` o `60 fps`, con `batch_size=1`, `dtype=float32`, preservando durata e sincronia audio).
- **Garanzia Dual-Output:** il video originale del Pass 1 (`{job_id}_original.mp4`) viene salvato subito prima di inviare `POST /free` a ComfyUI. Il Pass 2 gira nella coda GPU unica in stato **`upscaling`** (mostrando barra percentuale in-place e pulsante `Annulla`). Al termine compaiono nello Storico i due player affiancati (**Originale** vs **Post-Processato**), il pulsante **Elimina** con conferma (solo sul file enhanced) e l'export **ZIP** completo.

## Video oltre 15 secondi (Durata estesa)

Nella scheda della durata (passo 3 · Modificatori) attiva **Durata estesa** e scrivi la durata totale. Vale per tutti i template, Character Swap compreso (qui il limite è la lunghezza del video sorgente, con il pulsante **Usa tutto il video sorgente**).

**Come funziona.** Il video viene diviso in clip lunghe quanto consente la tua scheda (6 GB: 124 frame, 8 GB: 192, 16 GB: 345). Ogni clip riparte dagli ultimi 39 frame (1,6 s) della precedente, copiati direttamente nei latenti: non si passa da immagini. Alla fine le clip vengono unite e codificate una volta sola. La sovrapposizione costa circa il 20% di calcolo in più su 8 GB.

**Testi.** Il prompt unico viene diviso da solo: inquadrature, tempi e frasi del dialogo vengono distribuiti in ordine. In **Testi per singola clip** puoi scrivere cosa succede e cosa viene detto in ogni tratto, e scegliere se la clip **continua** la precedente o parte con uno **stacco**.

**Durante la generazione** il pannello del lavoro mostra la clip in corso, il tempo stimato (dalla seconda clip) e i link alle clip già pronte: guardale man mano, e se una non ti convince puoi annullare.

**Dallo Storico** (dettaglio del lavoro, riquadro *Clip del video lungo*):
- **Riprendi** dopo un errore, un annullamento o la chiusura dell'app: le clip già fatte non vengono rifatte;
- **Rigenera da qui**: rifà quella clip e le successive che la continuano (fino al prossimo stacco) con un seed nuovo; le versioni precedenti restano in `old/`;
- **Prolunga**: aggiunge altri secondi in coda a un video già finito, ripartendo dal latente dell'ultima clip. Scrivi quanti secondi e, se vuoi, cosa succede e cosa viene detto. Si può ripetere senza un limite fisso; il video precedente resta in `old/`;
- **Elimina clip parziali**: libera spazio, il video finale resta, ma non si può più prolungare o rigenerare.

**Video lungo a scene.** È un template del passo 1: al passo 3 trovi l'elenco delle scene, ognuna con durata, azione, battuta e passaggio (**stacco** o **continua**). Una scena più lunga di una clip viene divisa da sola. Con **Dividi in scene con AI** scrivi il racconto e l'elenco si compila (serve un provider AI configurato). Camera, luci, stile e musica valgono per tutto il video.

**Limiti.** Si possono prolungare solo i video generati con la durata estesa e composti da almeno due clip: i video normali e quelli importati non hanno il latente salvato. Oltre il minuto colori, volti e voce possono cambiare a poco a poco. Le immagini di riferimento vengono usate in ogni clip; in FL2VA la prima immagine apre il video e l'ultima lo chiude.

## Troubleshooting 8 GB VRAM

- Con pesi GGUF (`viggle_remake_swap-Q4_K_M.gguf`, 14.3 GB), imposta `--reserve-vram` nelle regole avanzate (es. `0.9`–`4.0`) per evitare errori CUDA durante i picchi delle attivazioni e consentire lo streaming fluido da RAM di sistema.
- Mantieni `short_edge = 480` e `frames <= 124` su schede da 8 GB VRAM. I primi ~2–3 minuti a `0/6` servono all'inizializzazione del modello offloaded prima del primo step di sampling.
