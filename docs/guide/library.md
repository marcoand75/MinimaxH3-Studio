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
