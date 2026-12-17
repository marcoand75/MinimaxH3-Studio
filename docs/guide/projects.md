# Progetti

L'archivio **Progetti** salva configurazioni complete (immagini, risorse M3,
titolazioni, tier e parametri) riapribili in un clic.

![Archivio progetti](../UI/screenshots/09-progetti.png)

## Cosa salva un progetto

- le **immagini di riferimento** con il loro slot e ruolo;
- le **risorse M3** (video/audio di riferimento);
- le **titolazioni** a video;
- il **tier** e tutti i **parametri** di generazione;
- il **prompt** composto.

Le **descrizioni AI** delle immagini di riferimento vengono salvate con
l'immagine: riaprendo il progetto il prompt composto torna identico, senza
rigenerare le descrizioni.

## Azioni

| Azione | Effetto |
| --- | --- |
| **Apri** | Carica il progetto nello Studio |
| **Esporta .zip** | Scarica `mmh3s-<progetto>.zip` |
| **Elimina** | Rimuove il progetto e le sue risorse |

## Esportazione .zip

L'esportazione usa la finestra di sistema "Salva come": scegli il percorso e il
nome del file (`mmh3s-<progetto>.zip`). Lo ZIP contiene `project.json` e tutti
gli asset. Se annulli la finestra non succede nulla; se il browser non supporta
la scelta del percorso si usa il download classico.

## Conferma prima di caricare

Se modifichi un progetto non salvato e apri un job dallo storico o un altro
progetto, l'app chiede:

> *Il progetto corrente non è salvato. Vuoi salvarlo prima di caricare un altro
> progetto?*

- **Sì** → salva il progetto, poi carica il nuovo;
- **No** → carica comunque (le modifiche non salvate vanno perdute).

Se il progetto non ha ancora un nome, l'app chiede di assegnarlo prima di
procedere, invece di sovrascrivere.

## Barra del progetto

In alto nello Studio la barra mostra il nome del progetto corrente o
"Nuovo progetto (non salvato)". Da qui si accede a **Salva**, **Salva come…**,
**Nuovo**, **Importa .zip** ed **Esporta .zip**.
