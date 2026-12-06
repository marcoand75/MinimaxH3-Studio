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
3. Si apre il browser su `http://127.0.0.1:8000`:
   - se il setup ha trovato tutti i modelli → direttamente la **Dashboard**;
   - altrimenti → **Setup Wizard** (tab arancione in alto).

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

## 4. Tab Studio & API — generazione video

1. **Immagini di riferimento (1-9)**: "+ Aggiungi Immagini" (multi-selezione).
   Ogni miniatura ha badge `<Image N>`, pulsante **+ Tag** (inserisce il tag
   nel prompt) e **×** (rimuove). L'ordine di caricamento è l'ordine con cui il
   modello vede le reference (`<Picture 1>`, `<Picture 2>`, ...).
2. **Prompt**: testo strutturato libero. I tag `<Image N>` sono la convenzione
   testuale; il conditioning visivo è sempre ancorato all'ordine delle
   immagini caricate.
3. **Parametri**:
   - **Modello**: Standard (int8, 19,5 GB · 12 GB+ VRAM) / Fast (w6a8, 14,9 GB · 8 GB) / Ultra (NF4, 16 GB · 6 GB con offload). Compaiono solo i modelli presenti su disco;
    - **Anteprima live**: frame a ~300 px durante i passi (VHS latent preview). Se attiva, il motore viene riavviato con `--preview-method latent`; richiede il custom node `ComfyUI-VideoHelperSuite`;
    - **Modalità**: Full Quality (20 step) o Turbo LoRA (8 step);
   - **Steps / Durata / Aspect Ratio / Megapixels / Seed** (-1 = casuale);
   - 10 s generano 243 frame (regola H3: `frames % 17 == 5`).
4. **Genera Video + Audio Stereo**: il job entra in coda FIFO (un job alla
   volta sulla GPU). Barra di avanzamento passo-passo, player MP4 integrato,
   pulsante **Scarica MP4**.
5. **Interrompi**: annulla il job in esecuzione (interrupt del sampler).

### Parametri consigliati (8 GB VRAM)

| Scenario | Megapixels | Steps | Turbo LoRA | Durata |
| --- | --- | --- | --- | --- |
| Prova rapida | 0.3 | 8 | on | 2-3 s |
| Default | 0.4 | 8 | on | 5-10 s |
| Massima qualità | 0.98 | 20 | off | 5 s |
| 9 reference | 0.4 | 8 | on | 5 s |

## 5. Tab Motore & VRAM

- **Start Engine**: avvia/riavvia il processo ComfyUI (attesa readiness).
- **Stop Engine (Free 100%)**: termina il processo e libera tutta la VRAM.
- **Restart Engine**: stop + risincronizzazione modelli + start.
- **Unload Models (Mantieni Server)**: `POST /free` — scarica UNet/CLIP/VAE
  dalla VRAM senza riavviare (utile tra job lunghi).
- **Preload Models**: carica i pesi in anticipo (primo job più veloce).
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