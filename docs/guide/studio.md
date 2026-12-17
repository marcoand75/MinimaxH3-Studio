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

- **M1** — conservazione (volto, abbigliamamento, corporatura);
- **M2** — multi-riferimento (quante immagini usare insieme);
- **M3** — reference video/audio aggiuntive;
- **M4** — budget di memoria e numero massimo di inquadrature.

![Modificatori](../UI/screenshots/05-studio-step3-modificatori.png)

## Passaggio 4 — Parametri

Modello (Standard/Fast/Ultra), qualità (draft/full/turbo), formato (9:16,
16:9, 1:1), durata, megapixel, seed e preset di qualità.

![Parametri](../UI/screenshots/06-studio-step4-parametri.png)

### Prompt composto e pulsanti AI

Il prompt è generato automaticamente da template e impostazioni e resta
modificabile a mano. Con **Attiva AIMODE** attivo compaiono due pulsanti ✨ nella
barra dell'editor:

| Pulsante | Cosa fa |
|---|---|
| **🤖 Componi con AI** | ricompone il prompt da zero a partire da scena, azione, setting e descrizioni delle immagini |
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
