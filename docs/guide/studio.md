# Studio — flusso guidato in 6 passaggi

Lo Studio è il cuore dell'app: una procedura guidata che porta dal tipo di
lavoro alla generazione, con indicatore orizzontale in alto che mostra il passo
corrente e i passi già completati (cliccabili per tornare indietro).

![Flusso a 6 passaggi](../UI/screenshots/02-studio-step1.png)

## I 6 passaggi

| # | Passaggio | Cosa fai |
| --- | --- | --- |
| 1 | **Tipo lavoro** | Scegli il tier (Soggetto+Ambiente, Multi-soggetto, Avatar, …) |
| 2 | **Immagini** | Carichi le reference e assegni il ruolo a ogni slot |
| 3 | **Modificatori** | M1-M4: conservazione, multi-riferimento, budget, durate |
| 4 | **Parametri** | Modello, qualità, formato, durata, seed |
| 5 | **Stile** | Camera, luce, musica, stile, dialogo |
| 6 | **Review** | Diagramma del flusso, riepilogo e avvio generazione |

Un **banner rosso in alto** indica in tempo reale il motivo per cui non puoi
avanzare (tier mancante, slot obbligatori non compilati, modello assente, …).
Sparisce appena completi la selezione.

## Passaggio 1 — Tipo lavoro

Ogni **tier** definisce quanti slot immagine servono e come vengono usati nel
prompt. La griglia mostra il tier selezionato e una barra "Tier selezionato"
restà sempre visibile.

![Selezione tier](../UI/screenshots/02-studio-step1.png)

Tier disponibili: `Soggetto + Ambiente`, `Multi-soggetto`, `Trasferimento
attributi`, `Style transfer`, `Avatar parlante`, `Reel avatar`, `Avatar duo`,
`Prodotto`, `Slideshow animato`, `Promo tecnica`.

## Passaggio 2 — Immagini

Carichi le immagini dalla **Libreria** (o dal disco). Ogni slot ha:

- un **selettore di ruolo** (Personaggio, Scena, Oggetto, …) che determina la
  categoria della libreria mostrata;
- un **selettore "Da Libreria"** filtrato sulla categoria del ruolo;
- la **miniatura** con il numero `<Picture N>` che comparirà nel prompt.

![Slot immagini con ruoli](../UI/screenshots/04-studio-step2-immagini-caricate.png)

I ruoli vengono **riallineati al loro slot** anche dopo un reload dallo storico
o dall'apertura di un progetto: lo slot "Scena" mostra sempre le scene, lo slot
"Oggetto" sempre gli oggetti.

Con **Attiva AIMODE** attivo, lo slot di un'immagine caricata dal disco mostra
il pulsante **✨ Descrivi**: il modello vision descrive la foto e la
descrizione entra nel prompt accanto al ruolo, come le descrizioni prodotte
in Libreria.

## Passaggio 3 — Modificatori

I modificatori M1-M4 controllano come il motore tratta le reference:

- **M1** — ancoraggio temporale (keyframe: primo/ultimo fotogramma). L'immagine viene
  davvero agganciata al primo e/o all'ultimo frame tramite il nodo `MiniMaxH3AddGuide`
  (primo+ultimo richiede 2 immagini) e il prompt resta su un'unica inquadratura;
- **M2** — modalità di conservazione dell'ambiente (spunto, layout parziale, scena bloccata);
- **M3** — reference video/audio aggiuntive (max 3 video e 3 audio). I file vengono caricati
  nel motore e passati al nodo come `<Video N>` (2–15 s, letti a 24 fps) e `<Audio N>`; nel
  prompt compaiono con la loro retention (video: `fully_preserved`/`partially_preserved`/
  `attribute_transfer`/`weak_reference`; audio: `fully_copy`/`partially_copy`/`reference`/
  `weak_reference`);
- **M4** — durata del video e numero massimo di inquadrature (tagli).

**Durata (M4):** oltre ai preset **5 / 10 / 15 s** puoi inserire una **durata personalizzata**
(1–15 s, ad es. `7.3`). In produzione la durata viene sempre arrotondata **per eccesso** alla
griglia del modello MiniMax H3: `frame = 17n + 5` a 24 fps (es. `7.3 s → 175 frame ≈ 7,29 s`,
`6 s → 158 frame ≈ 6,58 s`); la UI mostra subito i frame e i secondi effettivi. Sotto ~5 s
(124 frame) il modello lavora fuori dal range di addestramento. Per le durate libere il numero
massimo di tagli segue la fascia preset inferiore (es. 12 s → limiti dei 10 s). Il profilo VRAM
può comunque ridurre la durata (6 GB: 124 frame · 8 GB: 192 frame · 16+ GB: 362 frame) e lo
segnala tra gli avvisi del job.

Nel template **Character Swap** M4 offre anche **Durata originale del video**: usa la lunghezza
del video sorgente, arrotondata per difetto al valore `17n + 5` valido più vicino (max 345 frame
≈ 14,38 s; es. sorgente 11 s → 260 frame ≈ 10,83 s). Se la durata scelta supera il limite
della tua GPU, l'anteprima avvisa subito a quanti secondi verrà ridotta.

**Character Swap — risoluzione e pins:** Viggle Remake accetta solo `short_edge` da 480 a
736 a passi di 32: le opzioni sono 480 (default), 576 (sperimentale) e 736 (1280×736). I pins
sono validi solo se ce n'è uno per ogni foto: con più foto l'opzione «Ancora al frame 0» è
disattivata. Valori non validi arrivati via API vengono corretti dal backend e segnalati tra gli
avvisi del job. Il text encoder resta su CPU come nel Ref2VA.

![Modificatori](../UI/screenshots/05-studio-step3-modificatori.png)

## Passaggio 4 — Parametri

Modello (Standard/Fast/Ultra), qualità (draft/full/turbo), formato (9:16,
16:9, 1:1), durata, megapixel, seed e preset di qualità. Nel post-processing
l'opzione **60 fps** interpola 24 → 120 fps con RIFE e tiene un frame ogni due,
così la durata e la sincronia con l'audio restano identiche.

![Parametri](../UI/screenshots/06-studio-step4-parametri.png)

In modalità **Personalizzato** ci sono anche due alternative facoltative, da scaricare prima in
Configurazione, **Componenti facoltativi**:

- **Video VAE → CrispVAE**: fotogrammi più nitidi, ma più VRAM del VAE INT8;
- **Modalità Campionamento → AnyFlow (4)**: 4 step con una LoRA diversa dalla Turbo.

Se il componente non è installato lo Studio lo segnala sotto il campo e il job usa la scelta standard.

### Prompt composto e pulsanti AI

Il prompt è generato automaticamente da template e impostazioni e resta
modificabile a mano. Con **Attiva AIMODE** attivo compaiono due pulsanti ✨ nella
barra dell'editor:

| Pulsante | Cosa fa |
|---|---|
| **🤖 Componi con AI** | parte dal prompt composto localmente (tag, retention e tempi già corretti) e lo riscrive in modo più cinematografico usando scena, azione, setting, descrizioni delle immagini, durata effettiva e limiti del tier |
| **✨ Migliora prompt** | migliora il prompt **già composto**, mantenendone le 6 sezioni, i tag `<Picture N>` e il dialogo `<d>…</d>` |

Entrambi ricevono il contesto completo della scena: setting, camera, luci,
stile, musica, uso della scena, azione, dialogo, testo sovrapposto, titoli e
la descrizione di ogni immagine di riferimento con il suo ruolo. L'AI viene
istruito a non contraddurre questi contenuti.

:::tip
Il pulsante **✨ Migliora** accanto a «Descrizione azione», «Testo parlato» e
«Dettagli extra» migliora quei singoli campi, con lo stesso contesto.
:::

## Passaggio 5 — Stile

Camera (push, static, orbit), luce (volumetric, studio, …), musica, stile
(visuale) e testo parlato (`<d>`).

![Stile](../UI/screenshots/07-studio-step5-stile.png)

## Passaggio 6 — Review e conferma

Il diagramma mostra il **fan-in** delle reference verso il blocco di
generazione, il prompt composto e il pulsante **Esegui generazione**. Da qui si
lancia la generazione: il job va in coda e il monitoraggio appare a destra.

![Review](../UI/screenshots/08-studio-step6-review.png)

## Torna indietro in qualsiasi momento

I passaggi completati restano cliccabili nell'indicatore: puoi cambiare i ruoli
o i parametri senza ricominciare da capo.
