# Intel Arc (sperimentale)

Disponibile dalla versione **1.4.1**.

> **Stato: sperimentale, mai provato su una scheda Intel reale.** L'installazione e la
> generazione sono state verificate solo con test automatici. Il percorso NVIDIA resta quello
> predefinito e non cambia.

## Requisiti

| Voce | Requisito |
| --- | --- |
| GPU | Intel Arc **serie B**: B570, B580, Pro B50, Pro B60, Pro B70 |
| Sistema | Windows 11 x64 con driver Intel aggiornato |
| Python | **3.13** (i componenti Intel sono compilati solo per questa versione) |
| RAM | almeno 32 GB: i pesi del modello passano dalla RAM alla VRAM |

Non sono supportate la serie A, le GPU integrate e Linux.

## Attivazione

Nuova installazione (con una Arc serie B e nessuna NVIDIA, il setup interattivo lo propone):

```powershell
powershell -ExecutionPolicy Bypass -File setup\Setup.ps1 -Gpu intel
```

Installazione esistente, con l'app **chiusa**, dalla cartella dell'app:

```powershell
runtime\venv\Scripts\python.exe -m app.bootstrap_engine --gpu xpu
```

Sistema, versione di Python e scheda vengono controllati prima di modificare qualsiasi file.
`engine.gpu_backend` in `config.json` diventa `xpu` solo a installazione riuscita.

Per tornare a NVIDIA:

```powershell
runtime\venv\Scripts\python.exe -m app.bootstrap_engine --gpu cuda
```

Se la conversione si interrompe a metà, lo stesso comando ripristina il motore NVIDIA.

## Cosa viene installato

Le versioni sono bloccate in `app/gpu_backend.py` e vanno aggiornate tutte insieme.

| Componente | Versione |
| --- | --- |
| ComfyUI | v0.46.4 |
| PyTorch / torchvision / torchaudio | 2.13.0+xpu / 0.28.0+xpu / 2.11.0+xpu |
| [ComfyUI-Intel-Arc-XPU](https://github.com/wildersa/ComfyUI-Intel-Arc-XPU) | v0.2.11 |

ComfyUI-Intel-Arc-XPU è un progetto **di terze parti** con file binari precompilati. Il setup ne
controlla il commit e le impronte SHA-256 prima di installarli. L'autore lo ha provato soprattutto
su una B70 da 32 GB, non sulla B580.

## Differenze rispetto a NVIDIA

- DynamicVRAM viene attivato esplicitamente e almeno 2 GB di VRAM restano riservati a Windows.
- Sotto i 20 GB di VRAM valgono i limiti della fascia **8 GB** (risoluzione, durata, reference).
  Per forzare un'altra fascia si usa l'override della VRAM.
- I nodi H3-Optimizations e SageAttention non vengono usati: i loro kernel sono per NVIDIA/AMD.
- Character Swap usa il modello **INT8** (`viggle_remake_swap_pruned_int8_convrot.safetensors`),
  che va scaricato, al posto del GGUF.
- La percentuale di utilizzo GPU mostra `N/D`; la VRAM viene letta dal motore.

## Segnalare una prova

Nella [issue #10](https://github.com/marcoand75/MinimaxH3-Studio/issues/10) indicare scheda, RAM,
driver, risoluzione, durata, tempo di generazione e il log della console motore. All'avvio devono
comparire `DynamicVRAM support detected and enabled` e `Found comfy_kitchen backend xpu`.
