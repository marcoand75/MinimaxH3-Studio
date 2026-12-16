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

## Percorsi, Slot & Rete

Scanner della cartella modelli, file per slot (con validazione degli header),
directory di sistema (temp, output), porta server e API Key.

![Percorsi e slot](../UI/screenshots/14-config-percorsi.png)

## Aggiornamenti & Info

Verifica aggiornamenti, note di release e informazioni sul sistema.
