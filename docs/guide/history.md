# Storico

Il **Storico** elenca tutti i job con stato, date, durata, modello e immagini,
con azioni per ricaricarli, rieseguirli o eliminarli.

![Storico job](../UI/screenshots/11-storico.png)

## Colonne

| Colonna | Contenuto |
| --- | --- |
| ID | identificativo del job (troncato) |
| Stato | `completato`, `interrotto`, `annullato`, `queued`, `running` |
| Creazione / Fine | date e ora in fuso locale |
| Progetto | nome del progetto associato |
| Durata video / Tempo elaborazione | durate in secondi |
| Modello | profilo usato |
| Immagini | numero di reference |

Le colonne sono ordinabili (clic sull'intestazione).

## Azioni

| Azione | Effetto |
| --- | --- |
| **Dettagli** | pannello con prompt, parametri, reference usate ed enhancer |
| **Anteprima** | player del video generato |
| **MP4** | scarica il file video |
| **Ricarica** | riporta prompt, parametri e immagini nello Studio e atterra su **Review** |
| **Esegui** | riesegue il job creandone uno nuovo in coda (resti sullo storico) |
| **×** | elimina il job |

## Ricarica e conferma

**Ricarica** porta il job nello Studio sul passo **Review e conferma**, pronto
per la generazione. Se il progetto corrente ha modifiche non salvate, l'app
chiede se salvarlo prima di procedere.

Le **descrizioni AI** delle immagini di riferimento vengono ripristinate insieme
alle immagini: il prompt composto torna identico a quello del job originale.

**Esegui** riaccoda il job senza cambiare schermata: la lista si aggiorna e
resti sullo storico.

## Stati speciali

- Al **riavvio del server** i job rimasti `queued`/`running` vengono marcati
  `interrupted`.
- I job con immagini di riferimento non più disponibili mostrano un avviso se
  provi a rieseguirli.
