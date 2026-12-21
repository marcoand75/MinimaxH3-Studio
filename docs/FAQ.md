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

**Funziona con una scheda Intel Arc?**
Dalla 1.4.1 c'è un supporto **sperimentale** per la serie B su Windows 11 con Python 3.13, mai provato
su una scheda reale. Si attiva solo su richiesta con `setup\Setup.ps1 -Gpu intel`; chi usa NVIDIA non
deve fare nulla. Requisiti e limiti in [`INTEL_ARC.md`](INTEL_ARC.md).

**Funziona su Linux?**
Sì, in modo sperimentale, con GPU NVIDIA: vedi [`LINUX.md`](LINUX.md).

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

**Che tag devo usare nel prompt?**
`<Picture N>` per le immagini, `<Video N>` e `<Audio N>` per le reference M3, numerati per
tipo. Il nodo presenta le reference al modello in ordine di caricamento e il composer ordina
le immagini per ruolo (personaggio, secondo personaggio, outfit, oggetto, stile, scena): il
prompt composto usa già la numerazione giusta. Il vecchio `<Image N>` non corrisponde ai tag con cui il
nodo presenta le reference al modello.

**Posso usare file `.gguf`?**
Sì: imposta lo slot su un file `.gguf` (tab Modelli & Percorsi o
`PUT /api/v1/models/assets`). I loader commutano automaticamente su
`UnetLoaderGGUF`/`CLIPLoaderGGUF`.

**Come uso gli embeddings MiniMaxH3?**
Scrivi nel prompt `embedding:minimaxh3_art_is_explosion` (nome file senza
estensione). Gli embedding devono essere raggiungibili dalla libreria modelli
puntata.

**La UI richiede Internet?**
No: l'interfaccia è interamente locale. Internet serve solo per installare il motore, scaricare i
modelli, cercare aggiornamenti o usare un provider AI online.

**Il job fallisce con errore sul nodo 136.**
Cause tipiche: 0 reference o più di 9 (ne servono da 1 a 9), prompt vuoto,
riferimento non decodificabile. Il messaggio d'errore riporta il nodo ComfyUI
interessato.

## Assistente AI

**Non vedo i pulsanti ✨ (Migliora prompt, Descrivi).**
L'AI è disattivata per impostazione predefinita. In Configurazione attiva
«Attiva AIMODE», configura un provider e salva. Con l'opzione spenta i pulsanti
sono nascosti e le endpoint generative rispondono `400`.

**Quale provider posso usare?**
Qualsiasi API OpenAI-compatible: Ollama in locale (`http://localhost:11434/v1`),
OpenAI, LM Studio, vLLM. Servono un **Chat Model** (compone e migliora i testi) e
per la descrizione delle immagini un **Vision Model**. Nei provider locali la
API Key può restare vuota.

**«Testa connessione» funziona anche con AIMODE disattivato.**
Sì, per progetto: quel pulsante serve proprio a configurare il provider, quindi
non è soggetto alla guardia. Le endpoint che generano contenuto lo sono.

**Le descrizioni AI cambiano il prompt ogni volta?**
No. La descrizione salvata per foto è quella che finisce nel prompt accanto al
ruolo. Cambiando foto nello slot cambia la descrizione usata; il prompt composto
non viene ricalcolato da solo dopo una modifica manuale o un enhance AI.

**Ho aggiornato l'app ma l'AI migliora il testo come prima.**
I prompt di sistema sono salvati nel config su disco e non vengono aggiornati
automaticamente. In Configurazione → «Ripristina default prompt» e poi «Salva».

**Quanto costa (in tempo) la descrizione automatica?**
Una chiamata al vision model per foto. Con tre foto in un item, tre chiamate in
sequenza. Il pulsante segnala quante descrizioni hanno avuto successo.

**L'AI può inventare cose che non ci sono nelle immagini?**
I prompt di sistema impongono di descrivere solo ciò che è visibile e di non
contraddire il contesto ricevuto (scena, setting, azione, dialogo). Non è una
garanzia assoluta: per i dettagli critici conviene rileggere il testo generato.

## Sviluppo e rilascio

**Dove sta la versione?**
`VERSION` alla radice e `app_version` nel `config.json` dell'installazione.

**Come costruisco i pacchetti?**
`pwsh tools/build_portable.ps1 -WithWheelhouse` (zip + wheelhouse) e
`pwsh tools/build_installer.ps1 -WithWheelhouse` (installer, richiede Inno
Setup 6). Dettagli in `docs/BUILD.md` e `docs/RELEASE.md`.

**Posso contribuire?**
Vedi `CONTRIBUTING.md` nel repository: test offline, commit in italiano in
stile Conventional Commits, documentazione bilingue.