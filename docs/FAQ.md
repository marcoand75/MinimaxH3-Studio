# Domande frequenti (FAQ)

## Installazione

**Il setup non trova Python.**
Serve Python 3.12/3.13 di sistema per il primo setup (il pacchetto
`-setup.exe` e lo zip usano il Python di sistema per creare il venv). Scaricalo
da python.org e ri-lancia `setup\Setup.ps1`. In alternativa usa il pacchetto
portable con Python embedded incluso.

**Posso installare su chiavetta/disco esterno?**
Sì: l'app è portabile e non richiede privilegi di amministratore. Spostando la
cartella, i percorsi derivati vengono riallineati al primo avvio; i percorsi
personalizzati restano intatti.

**Il setup non trova i miei modelli.**
L'auto-rilevamento cerca in `M:\ComfyUI_windows_portable\ComfyUI\models` e in
alcune posizioni standard. Se i tuoi file sono altrove, passa
`-ModelsDir <cartella>` oppure usare il file-picker nel Setup Wizard. I file
modello non vengono mai copiati.

**Devo riscaricare i modelli?**
No. Il setup li punta per percorso assoluto dalla libreria esistente.

**Posso aggiornare senza perdere le impostazioni?**
Sì: l'aggiornamento rileva l'installazione esistente, fa il backup di
`config.json` e installa solo i file realmente cambiati. Configurazioni, API
Key, output e dati utente sono preservati (vedi `docs/INSTALLER.md`).

**L'installer chiede privilegi di amministratore?**
No: `PrivilegesRequired=lowest`, installazione in spazio utente.

## Uso

**Il motore non si avvia ("motore non trovato").**
Esegui `py -m app.bootstrap_engine` dalla cartella di installazione oppure
ri-lancia il setup senza `-SkipEngine`. Il log del motore è visibile nel tab
Motore & VRAM.

**VRAM piena / Out of Memory.**
Riduci i megapixel (0.3-0.4), attiva la Turbo LoRA (8 step), durata più breve,
poi `POST /api/v1/models/unload` tra un job e l'altro. In caso estremo:
`Stop Engine` (libera il 100%) e riavvia.

**Perché 10 secondi generano 243 frame e non 240?**
È la regola H3: `frames % 17 == 5` (240 → 243). Il calcolo replica esattamente
il nodo `ComfyMathExpression` del workflow campione.

**I tag `<Image 1>` nel prompt contano davvero?**
Sono la convenzione testuale ereditata dal workflow campione. Il modello riceve
le reference presentate automaticamente come `<Picture N>` in ordine di
caricamento: l'ordine delle immagini è ciò che conta.

**Posso usare file `.gguf`?**
Sì: imposta lo slot su un file `.gguf` (tab Modelli & Percorsi o
`PUT /api/v1/models/assets`). I loader commutano automaticamente su
`UnetLoaderGGUF`/`CLIPLoaderGGUF`.

**Come uso gli embeddings MiniMaxH3?**
Scrivi nel prompt `embedding:minimaxh3_art_is_explosion` (nome file senza
estensione). Gli embedding devono essere raggiungibili dalla libreria modelli
puntata.

**La UI non si apre / CDN non caricano.**
La UI usa Tailwind e Alpine.js via CDN: la prima apertura richiede Internet.
Il server API funziona comunque (curl/REST).

**Il job fallisce con errore sul nodo 136.**
Cause tipiche: 0 reference o più di 9 (ne servono da 1 a 9), prompt vuoto,
riferimento non decodificabile. Il messaggio d'errore riporta il nodo ComfyUI
interessato.

## Sviluppo e rilascio

**Dove sta la versione?**
`VERSION` alla radice e `app_version` nel `config.json` dell'installazione.

**Come costruisco i pacchetti?**
`pwsh tools/build_portable.ps1 -WithWheelhouse` (zip + wheelhouse) e
`pwsh tools/build_installer.ps1 -WithWheelhouse` (installer, richiede Inno
Setup 6). Dettagli in `docs/BUILD.md` e `docs/RELEASE.md`.

**Posso contribuire?**
Vedi [`CONTRIBUTING.md`](../CONTRIBUTING.md): test offline, commit in italiano
in stile Conventional Commits, documentazione bilingue.