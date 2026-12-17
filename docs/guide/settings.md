# Configurazione

Il tab **Configurazione** raggruppa hardware, motore, AI Assistant, percorsi e
informazioni in cinque sotto-pannelli.

![Configurazione — Hardware](../UI/screenshots/12-configurazione-hardware.png)

## Hardware, Modelli & LoRA

Rileva la scheda video e la RAM di sistema e consiglia il profilo di modelli e
la qualità in base alla VRAM disponibile. Puoi forzare un valore (6/8/16/24+ GB
VRAM, 16/32/64+ GB RAM) invece dell'auto-rilevamento. Mostra anche i modelli
consigliati per la tua fascia (Ref2VA INT8, FL2VA, Text Encoder, Video/Audio
VAE, acceleratori Turbo).

![Hardware e modelli](../UI/screenshots/12-configurazione-hardware.png)

## Motore & VRAM

Controlla il ciclo di vita del motore Mini-ComfyUI e le regole di generazione:

- **Start / Stop (Free 100%) / Restart / Unload Models**;
- text encoder su CPU, attention backend, reserve VRAM;
- resize reference e megapixel massimo;
- CFG fisso a 1.0;
- **Salva regole e riavvia motore** applica le modifiche.

![Motore e VRAM](../UI/screenshots/13-config-motore.png)

## AI Assistant (AIMODE)

Configura l'assistente AI che compone il prompt a partire dalle immagini e dai
parametri.

**L'opzione è disattivata per impostazione predefinita.** Quando **Attiva AIMODE**
è spento, i pulsanti con l'icona ✨ sono nascosti e le endpoint che generano
contenuto rispondono con un errore. La diagnostica «Testa connessione» resta
comunque disponibile: serve proprio a configurare il provider iniziale.

### Provider

Ogni provider è OpenAI-compatible (Ollama in locale, OpenAI, LM Studio,
vLLM, ecc.). Si configurano:

| Campo | Uso |
|---|---|
| **Base URL** | endpoint OpenAPI, es. `http://localhost:11434/v1` |
| **API Key** | facoltativa per i provider locali |
| **Chat Model** | usato per comporre e migliorare i testi |
| **Vision Model** | usato per descrivere le immagini |

Dopo aver scelto un modello, **Testa connessione** verifica la raggiungibilità
e carica l'elenco dei modelli disponibili.

### Prompt di sistema

Le istruzioni inviate all'AI sono personalizzabili (Vision, Enhance, Prompt
Director, Mermaid). **Ripristina default prompt** le riporta alle istruzioni
correnti dell'applicazione: i prompt salvati su disco non vengono aggiornati
automaticamente quando l'app introduce istruzioni migliori.

:::tip Contesto passato all'AI
Oltre al testo da migliorare, all'AI arrivano **setting, camera, luci, stile,
musica, uso della scena, azione, dialogo, testo sovrapposto, titoli e le
descrizioni di ogni immagine di riferimento** con il suo ruolo. I prompt di
sistema impongono all'AI di non contraddire questi contenuti, così il risultato
combacia con ciò che verrà effettivamente generato.
:::

## Percorsi, Slot & Rete

Scanner della cartella modelli, file per slot (con validazione degli header),
directory di sistema (temp, output), porta server e API Key.

![Percorsi e slot](../UI/screenshots/14-config-percorsi.png)

## Aggiornamenti & Info

Verifica aggiornamenti, note di release e informazioni sul sistema.
