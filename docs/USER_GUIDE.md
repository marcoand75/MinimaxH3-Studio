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
3. Si apre la **finestra dell'applicazione** (splash con il logo, poi il menu
   **Inizia** / **Configura / Gestisci**):
   - **Inizia** → Studio, flusso guidato in 5 passaggi;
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

## 4. Tab Studio & API — flusso guidato a 5 step

Lo Studio e' organizzato come procedura guidata con indicatore orizzontale in alto:

1. **Qualita'** — modello (Standard/Fast/Ultra con VRAM consigliata), modalita' (Full 20 step / Turbo 8), steps, durata, formato, megapixel, seed, anteprima live;
2. **Immagini** — carica 1-9 immagini, scegli il modello di scena (Personaggio + scena, Abiti/accessori, ...) e assegna a ogni miniatura uno dei ruoli previsti; puoi tornare qui in qualsiasi momento per cambiare solo i tag associativi;
3. **Prompt** — prompt pronti, opzioni (camera, luce, musica, uso scena, conservazione Volto/Indumenti/Corporatura, testo a schermo, note) e composizione automatica;
4. **Anteprima** — riepilogo parametri, miniature con ruoli e prompt completo;
5. **Genera** — avvio job; coda FIFO con avanzamento a blocchi, percentuale, tempo passato/ETA/ora di fine stimata, anteprima live ~300 px e player MP4.

I passaggi completati restano cliccabili: puoi cambiare tag associativi o parametri senza ricominciare.

### Storico job

Il tab **Storico** elenca tutti i job (stato, data, durata, modello, numero immagini) con azioni:

- **Ricarica**: riporta prompt, parametri e immagini nello Studio (passaggio 3);
- **Esegui**: riesegue il job creandone uno nuovo in coda;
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
  -d '{"prompt":"cinematic shot of <Image 1>","ref_images":[{"local_path":"M:\\refs\\person.png"}]}'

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