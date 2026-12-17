# Guida utente

Guida operativa completa a MiniMax H3 Studio & API Server, con screenshot
dell'interfaccia (tema chiaro). Per l'installazione vedi
[Installazione e aggiornamento](../INSTALLER.md); per l'architettura
[Architettura](../ARCHITECTURE.md); per gli endpoint [API](../API.md).

## In breve

L'app si apre con una **splash** (logo e barra di avanzamento) che copre
l'interfaccia finché i dati non sono pronti; poi compare la schermata principale
con la navigazione in alto: **Studio**, **Progetti**, **Libreria**, **Storico**,
**Configurazione**.

![Schermata di avvio](../UI/screenshots/00-boot-overlay.png)

## Sezioni

| Sezione | Cosa trovi |
| --- | --- |
| [Studio](studio.md) | il flusso guidato in 6 passaggi dalla selezione del tier alla generazione |
| [Progetti](projects.md) | archivio, salvataggio, apertura ed export .zip |
| [Libreria](library.md) | gestione delle immagini riutilizzabili e categorie |
| [Storico](history.md) | job passati, ricarica, riesegui, elimina |
| [Configurazione](settings.md) | hardware, motore, AI Assistant, percorsi, aggiornamenti |

## Assistente AI (opzionale)

L'assistente AI è disattivato per impostazione predefinita e si attiva in
Configurazione con «Attiva AIMODE». Con l'opzione attiva compaiono i pulsanti
✨ che descrivono le immagini con il vision model e migliorano i testi e il
prompt, ricevendo il contesto completo della scena.

| Cosa | Dove | Guida |
| --- | --- | --- |
| Configurare il provider e i prompt di sistema | Configurazione | [Configurazione](settings.md#ai-assistant-aimode) |
| Descrivere le foto di un prop o una scena | Libreria | [Libreria](library.md#descrizioni-automatiche-con-ai-vision) |
| Descrivere una foto caricata dal disco | Studio, passo 2 | [Studio](studio.md) |
| Comporre o migliorare il prompt finale | Studio, passo 4 | [Studio](studio.md) |

## Flusso rapido

1. **Avvia** l'app (`start.bat` o dal menu Start/desktop).
2. **Scegli il tipo di lavoro** (tier) nel passo 1 dello Studio.
3. **Carica le immagini** e assegna i ruoli nel passo 2.
4. **Regola modificatori e parametri** nei passi 3-5.
5. **Rivedi e genera** nel passo 6: il job va in coda e il monitoraggio appare a
   destra.

Un banner rosso in alto spiega sempre perché non puoi avanzare (tier mancante,
slot obbligatori non compilati, modello assente, …).
