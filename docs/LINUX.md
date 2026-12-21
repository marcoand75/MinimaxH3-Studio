# Installazione e avvio su Linux

MiniMax H3 Studio gira anche su Linux x86_64 con GPU NVIDIA. L'applicazione è la
stessa della versione Windows: cambiano solo gli script di avvio e di setup.

!!! warning "Supporto sperimentale"
    Il supporto Linux è stato introdotto nella 1.4.0 ed è **ancora da testare e verificare**
    su hardware reale (la CI esegue test offline e controllo degli script, ma non una
    generazione completa). Se trovi un problema aprilo su GitHub indicando distribuzione,
    driver NVIDIA e il log in `runtime/`.

## Requisiti

| Componente | Note |
| --- | --- |
| Distribuzione | consigliata Ubuntu 22.04 / 24.04 (o equivalente con glibc ≥ 2.28) |
| GPU | NVIDIA con driver recente (`nvidia-smi` funzionante, CUDA 13 supportata dal driver) |
| Python | 3.12 o 3.13 con `venv` (`sudo apt install python3 python3-venv`) |
| Strumenti | `git` (motore e custom node), `ffmpeg` consigliato (durata dei video sorgente), `xdg-utils` per aprire browser e cartelle |

Installazione dei pacchetti su Ubuntu/Debian:

```bash
sudo apt install python3 python3-venv git ffmpeg xdg-utils
```

## Setup

```bash
# Pacchetto della release: estrai e lancia il setup
tar -xzf MiniMaxH3-Studio-<versione>-linux.tar.gz
cd MiniMaxH3-Studio-<versione>
./setup/setup.sh

# Oppure dal codice sorgente (questa cartella)
./setup/setup.sh
```

Il setup chiede la cartella di installazione (default `~/.local/share/MiniMaxH3-Studio`),
la libreria modelli di un ComfyUI esistente (es. `~/ComfyUI/models`) e le cartelle di
output. Poi crea `runtime/venv`, installa le dipendenze, collega i modelli **senza
copiarli** e provisiona il motore (ComfyUI, PyTorch CUDA, custom node). Alla fine
aggiunge **MiniMax H3 Studio** al menu applicazioni.

Opzioni utili:

| Opzione | Effetto |
| --- | --- |
| `--desktop` | installa la finestra nativa (`pywebview[qt]`); senza, l'app si apre nel browser |
| `--models-dir DIR` | libreria modelli ComfyUI da usare |
| `--non-interactive` | nessuna domanda (installa nella cartella corrente) |
| `--skip-engine` / `--skip-torch` | salta il motore o PyTorch (es. per installarli dopo) |
| `--offline` | dipendenze dal wheelhouse `wheels/` del pacchetto |

`./setup/setup.sh --help` mostra tutte le opzioni.

## Avvio

```bash
./start.sh
```

- Con un ambiente grafico e `pywebview[qt]` installato si apre la finestra
  dell'applicazione (splash + menu Inizia/Configura), come su Windows.
- Altrimenti parte il server su `http://127.0.0.1:8000` (o su una porta libera,
  salvata in `runtime/last_port.txt`) e si apre il browser.
- `H3_NO_DESKTOP=1 ./start.sh` forza la modalità browser; `H3_NO_BROWSER=1 ./start.sh`
  avvia solo il server (macchina remota / headless: la UI resta raggiungibile dalla rete).

## Differenze rispetto a Windows

- **Percorsi dei modelli:** un `config.json` copiato da Windows contiene percorsi come
  `M:\...`: le cartelle dell'installazione vengono riallineate da sole, i file modello
  vanno reimpostati una volta da **Configurazione → Modelli & Percorsi** (o con
  `--models-dir` nel setup).
- **Chiusura del motore:** il motore ComfyUI gira in un gruppo di processi dedicato e
  riceve `SIGTERM` se l'applicazione termina anche in modo anomalo (su Windows lo fa il
  Job Object).
- **Aggiornamenti:** l'aggiornamento automatico scarica il pacchetto
  `*-linux.tar.gz` della release; le installazioni Windows continuano a scaricare solo lo
  zip Windows.
- **Finestra desktop:** usa Qt WebEngine invece di WebView2; la conferma di chiusura è
  quella nativa di pywebview.

## Problemi comuni

| Sintomo | Soluzione |
| --- | --- |
| `Modulo venv/ensurepip mancante` | `sudo apt install python3-venv` |
| La finestra non si apre, parte il browser | `./setup/setup.sh --desktop` oppure `runtime/venv/bin/pip install "pywebview[qt]"`; su alcune distro serve anche `libxcb-cursor0` |
| `CUDA GPU non rilevata` | verificare `nvidia-smi` e che PyTorch del venv sia la build CUDA: `runtime/venv/bin/python -c "import torch; print(torch.cuda.is_available())"` |
| Il pulsante «Apri cartella» non fa nulla | installare `xdg-utils` |
