# Libreria

La **Libreria** è l'archivio delle immagini riutilizzabili: personaggi, oggetti
e scene che puoi caricare negli slot dello Studio senza cercarle ogni volta sul
disco.

![Libreria](../UI/screenshots/10-libreria.png)

## Categorie

La libreria mostra tre categorie:

- **Avatars** — personaggi e soggetti;
- **Props** — oggetti e accessori;
- **Scenes** — ambienti e sfondi.

## Collegamento con gli slot dello Studio

Ogni slot dello Studio ha un **ruolo** (Personaggio, Scena, Oggetto, …). Il
selettore "Da Libreria" di ogni slot è **filtrato sulla categoria del ruolo**,
così lo slot "Scena" mostra solo le scene e lo slot "Oggetto" solo gli oggetti.

Questa corrispondenza resta corretta anche dopo:

- un reload di un job dallo **storico**;
- l'apertura di un **progetto salvato**;
- un **cambio di tier** (i ruoli vengono riallineati ai nuovi slot).

## Gestire gli item

- **Aggiungi** — carichi un'immagine e le assegni un nome;
- **Modifica** — rinomini, cambi descrizione o immagini associate;
- **Elimina** — rimuovi l'item.

Le immagini della libreria sono riferimenti: non vengono copiate negli slot, ma
collegate al file sorgente.

## Descrizioni automatiche con AI Vision

Con **Attiva AIMODE** attivo (vedi [Configurazione](settings.md#ai-assistant-aimode))
compaiono due pulsanti ✨ accanto al campo descrizione:

| Pulsante | Cosa fa |
|---|---|
| **✨ Descrivi da foto (Vision)** | descrive **ogni foto** della risorsa con il modello vision |
| **✨ Migliora** | riscrive la descrizione esistente in modo più cinematico e preciso |

Ogni foto descritta riceve un badge **AI ✓**: la descrizione è salvata **per
singola immagine**, non solo sull'item.

:::tip Perché la descrizione è per-foto
Un oggetto con tre foto ha tre descrizioni diverse. Quando inserisci l'item in
uno slot e poi passi alla seconda foto con le frecce ‹ ›, lo slot continua a
usare la descrizione della foto selezionata. È la descrizione che finisce nel
prompt finale, accanto al ruolo dell'immagine.
:::

:::note
Le chiamate Vision partono una per foto: con più immagini la richiesta richiede
altrettanto tempo. Le descrizioni non riuscite vengono segnalate nel messaggio
di conferma.
:::
