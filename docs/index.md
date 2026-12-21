# MiniMax H3 Studio & API Server

Documentazione del progetto. Questa pagina è l'indice del sito; il README
principale è nel repository su
[GitHub](https://github.com/marcoand75/MiniMaxH3-Studio) (italiano e English).

## Percorsi di lettura consigliati

| Se... | Vai a |
| --- | --- |
| vuoi **installare** o **aggiornare** | [Installazione e aggiornamento](INSTALLER.md) |
| usi **Linux** (sperimentale, da testare e verificare) | [Installazione su Linux](LINUX.md) |
| hai una **Intel Arc serie B** (sperimentale, mai provata su scheda reale) | [Intel Arc](INTEL_ARC.md) |
| vuoi **usare** la UI con screenshot | [Guida utente](guide/index.md) |
| vuoi la **guida completa** in testo | [Guida utente](USER_GUIDE.md) |
| integri il server da script/n8n | [Riferimento API](API.md) |
| vuoi capire **come è fatto** | [Panoramica tecnica](TECHNICAL.md), [Architettura](ARCHITECTURE.md) |
| ti servono i **modelli** | [Modelli e libreria M:](MODELS.md) |
| pubblichi su GitHub | [Build](BUILD.md), [Release](RELEASE.md) |
| vuoi usare l'**assistente AI** (descrizioni foto, prompt) | [Guida AI](guide/index.md#assistente-ai-opzionale), [FAQ AI](FAQ.md#assistente-ai) |
| hai un problema | [FAQ](FAQ.md), [Deployment](DEPLOYMENT.md) |
| vuoi sapere **perché** una scelta | [Decisioni architetturali](DECISIONS.md) |

## In sintesi

Server applicativo Windows e Linux (FastAPI; Linux dalla 1.4.0 e Intel Arc serie B dalla 1.4.1 sono sperimentali) che incapsula un motore **Mini-ComfyUI
headless** dedicato al workflow MiniMax H3 Reference-to-Video con audio stereo
nativo:

- Web UI completa (Setup Wizard + Studio + controllo motore + gestione modelli);
- REST API e WebSocket per automazioni (n8n, script, app);
- puntamento diretto dei modelli alla libreria `M:` (nessuna copia);
- ottimizzazioni VRAM per GPU 8 GB (H3-Optimizations, Turbo LoRA);
- assistente AI opzionale (AIMODE): descrive le immagini e migliora i prompt con il contesto completo della scena;
- setup portatile con aggiornamento incrementale che preserva i dati utente;
- licenza MIT per il codice, attribuzioni verificate per le terze parti.