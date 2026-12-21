# MiniMax H3 Studio

### Il tuo PC diventa uno studio video AI

[![Release](https://img.shields.io/github/v/release/marcoand75/MiniMaxH3-Studio?label=release)](https://github.com/marcoand75/MiniMaxH3-Studio/releases/latest)
[![CI](https://github.com/marcoand75/MiniMaxH3-Studio/actions/workflows/ci.yml/badge.svg)](https://github.com/marcoand75/MiniMaxH3-Studio/actions/workflows/ci.yml)
[![License](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Windows](https://img.shields.io/badge/Windows-10%2F11-0078D6)](docs/INSTALLER.md)
[![Linux](https://img.shields.io/badge/Linux-sperimentale-FCC624)](docs/LINUX.md)
[![Intel Arc](https://img.shields.io/badge/Intel%20Arc%20B-sperimentale-0068B5)](docs/INTEL_ARC.md)

Dai una foto, un'idea e qualche clic: MiniMax H3 Studio crea **video con voce, musica ed effetti sonori**,
direttamente sulla tua scheda video. Niente abbonamenti, niente crediti da ricaricare, niente code su server
di altri.

**[⬇ Scarica l'ultima versione](https://github.com/marcoand75/MinimaxH3-Studio/releases/latest)** ·
[Sito ufficiale](https://marcoand75.github.io/MinimaxH3-Studio/) ·
[Guida con screenshot](docs/guide/index.md) ·
[English](README.en.md)

![Lo Studio: qualità, durata, formato e miglioramenti video](web/assets/img/06-studio-step4-parametri.webp)

## Perché ti piacerà

- 🔒 **Resta tutto a casa tua.** Foto, testi e video vengono elaborati e salvati sul tuo computer.
- 💸 **Generi quanto vuoi.** Nessun costo per video: il programma è gratuito e open source.
- 🎮 **Basta una scheda da gaming.** È ottimizzato per GPU NVIDIA da 8 GB e si regola da solo sul tuo hardware.
- 🔊 **Il video nasce già con l'audio.** Dialoghi, musica ed effetti stereo creati insieme alle immagini.
- 🧭 **Non serve essere esperti.** Sei passi guidati, in italiano e in inglese, e un avviso chiaro se manca qualcosa.

## Cosa puoi creare

| | |
| --- | --- |
| 🎬 **Scene con i tuoi personaggi** | Unisci persone, oggetti e ambienti da un massimo di 9 foto. |
| 🗣️ **Avatar parlanti** | Scrivi il testo e il personaggio lo recita con il labiale. |
| 📱 **Reel e TikTok** | Formato verticale, contenuti in sovrimpressione e titoli a tempo. |
| 🎙️ **Interviste e podcast** | Due avatar che dialogano nella stessa scena. |
| 🛍️ **Spot di prodotto** | Vetrine e schede tecniche animate partendo dalle foto. |
| 👗 **Cambio abito e stile** | Trasferisci un outfit o un look visivo su un altro soggetto. |
| 🖼️ **Presentazioni animate** | Da 2 a 6 immagini trasformate in un unico video. |
| 🔁 **Character Swap** | Sostituisci il protagonista di un video mantenendo movimenti, inquadratura e audio originale. |

## Tutto in un'unica app

**📚 Libreria.** Salva personaggi, oggetti e scene con più foto, audio e descrizione. Li cerchi per nome e li
richiami nello Studio con un clic: ogni spazio ti propone solo le risorse adatte.

**📁 Progetti.** Immagini, impostazioni e testi restano insieme. Riapri un lavoro quando vuoi, oppure
esportalo e importalo in un file `.zip`.

**🕘 Storico.** Ogni video è lì con anteprima e impostazioni usate: riguardalo, scaricalo, ricaricalo nello
Studio o rigeneralo.

**🎨 Regia.** Scegli stile visivo, movimenti di camera, luci, musica, dialoghi e durata da 1 a 15 secondi.
14 preset rapidi ti fanno partire subito.

**✨ Assistente AI, se lo vuoi.** Descrive le tue foto e scrive il prompt per te. Funziona con modelli locali
(Ollama, LM Studio) o con un servizio online a tua scelta; è spento finché non lo attivi.

**🚀 Rifinitura finale.** Raddoppia la risoluzione e rendi il movimento più fluido, a 48 o 60 fps. L'originale
resta sempre al sicuro accanto alla versione migliorata.

**📊 Tutto sotto controllo.** Anteprima durante la generazione, coda dei lavori, consumo di memoria in tempo
reale e download dei modelli dall'app.

**🔄 Aggiornamenti senza pensieri.** L'app trova le nuove versioni e si aggiorna conservando impostazioni,
libreria e progetti.

| Stile e regia | Riepilogo prima di generare |
| :---: | :---: |
| ![Stile e regia](web/assets/img/07-studio-step5-stile.webp) | ![Riepilogo](web/assets/img/08-studio-step6-review.webp) |

## Sei passi, un video

**1.** Scegli cosa creare → **2.** Carica le foto → **3.** Decidi durata e riferimenti → **4.** Scegli
qualità e formato → **5.** Dai stile alla scena → **6.** Controlla e genera.

## Su quali computer funziona

| Piattaforma | Stato |
| --- | --- |
| **Windows 10/11 + NVIDIA** (8 GB di VRAM consigliati) | ✅ Piattaforma principale |
| **Linux x86_64 + NVIDIA** | 🧪 Sperimentale, da verificare su hardware reale · [guida](docs/LINUX.md) |
| **Windows 11 + Intel Arc serie B** (B570, B580, Pro B50/B60/B70) | 🧪 Sperimentale, mai provato su una scheda reale · [guida](docs/INTEL_ARC.md) |

Hai una Arc serie B o un PC Linux? La tua prova è preziosa:
[raccontaci com'è andata](https://github.com/marcoand75/MinimaxH3-Studio/issues).

## Inizia ora

1. Installa [Python](https://www.python.org/downloads/) 3.12 o 3.13 (per Intel Arc serve la 3.13).
2. [Scarica il pacchetto portable](https://github.com/marcoand75/MinimaxH3-Studio/releases/latest) ed estrailo
   dove preferisci.
3. Apri PowerShell in quella cartella e avvia il setup guidato:

   ```powershell
   powershell -ExecutionPolicy Bypass -File setup\Setup.ps1
   ```

4. Avvia `start.bat` e segui i sei passi.

Il motore e i modelli AI si scaricano a parte e occupano diverse decine di GB. Se li hai già, l'app li usa
dove si trovano, senza copiarli. Dopo l'installazione puoi generare anche senza Internet.

Su Linux: `./setup/setup.sh` e poi `./start.sh`. Con Intel Arc aggiungi `-Gpu intel` al comando del setup.

## Per approfondire

| Voglio… | Leggo |
| --- | --- |
| installare o aggiornare | [Installazione](docs/INSTALLER.md) · [Linux](docs/LINUX.md) · [Intel Arc](docs/INTEL_ARC.md) |
| imparare a usarlo | [Guida per schermate](docs/guide/index.md) · [Guida completa](docs/USER_GUIDE.md) · [FAQ](docs/FAQ.md) |
| scoprire le novità | [Changelog](CHANGELOG.md) · [Roadmap](docs/ROADMAP.md) |
| automatizzarlo (n8n, script, app) | [API REST e WebSocket](docs/API.md) |
| capire come funziona | [Panoramica tecnica](docs/TECHNICAL.md) · [Architettura](docs/ARCHITECTURE.md) · [Modelli](docs/MODELS.md) · [Regole motore](docs/RULES.md) |
| compilare o contribuire | [Build](docs/BUILD.md) · [Release](docs/RELEASE.md) · [Contribuire](CONTRIBUTING.md) · [Sicurezza](SECURITY.md) |

## Licenza

Il programma è distribuito con licenza **[MIT](LICENSE)**. I modelli AI hanno licenze proprie: controllale
prima di un uso commerciale ([dettagli](THIRD-PARTY-NOTICES.txt)). Usa solo immagini, voci e video per cui hai
i diritti o il consenso.
