# Durata estesa: stato del progetto e prove da fare (23 dicembre 2026)

## Stato

Fatto: nodi di continuazione e unione, pianificazione delle clip, coda con ripresa e rigenerazione, Pass 2 a pezzi,
interfaccia IT/EN, API, documentazione. Il codice è sul ramo `claude/project-thread-rwn8d7` (che include `claude/project-thread-mzrq78`); `main` è invariato.

Verificato senza GPU: test Python e JS (un solo controllo di `test_graph_offline.py`, "unet su M:", fallisce fuori
dal tuo PC anche senza queste modifiche), nodi su ComfyUI 0.47 in CPU, flusso nel browser con motore simulato.

**Non verificato:** nessuna generazione con i modelli veri.

## Prove reali (le lanci tu)

1. Chiudi l'app e riaprila (i nodi nuovi si copiano da soli all'avvio del motore).
2. Con l'app aperta, da `E:\PWA\MinimaxH3-Studio`, con il Python dell'app o qualunque Python 3:

```
python tools\test_video_lunghi.py
python tools\test_video_lunghi.py --dry-run all
python tools\test_video_lunghi.py --run A1,A2 --image C:\percorso\a.png
python tools\test_video_lunghi.py --run B,C,D --image C:\percorso\a.png --image2 C:\percorso\b.png
python tools\test_video_lunghi.py --run E --job <id del job C>
python tools\test_video_lunghi.py --run F,G --image C:\percorso\a.png --video C:\percorso\sorgente.mp4
```

Parti da A1 e A2 (circa 1 ora): se le giunzioni non sono buone è inutile fare il resto. Totale circa 6 ore e mezza.
I tempi sono stime dai tuoi lavori precedenti (Superdraft, 0,25 MP) e possono variare anche del 50%.

## Cosa guardare

- A1 contro A2: a ogni giunzione scatti, cambi di colore o di volume. Il metodo migliore diventa quello predefinito.
- B: la prima immagine apre il video, la seconda lo chiude.
- C: nessuna frase ripetuta o persa, voce uguale fra le clip.
- D: le clip già fatte non vengono rifatte; dopo la rigenerazione quelle vecchie sono in `old\`.
- E: stessa durata del video originale, audio in sincrono, nessuno scatto ogni 10 secondi.
- F: movimento allineato al sorgente dopo ogni giunzione.
- G: quanto derivano colori, volto e voce.
- In tutte: errori di memoria, in particolare con le ottimizzazioni H3 (attenzione sparsa) e la coda bloccata.

## Cosa manca

- Le prove qui sopra e le correzioni che ne escono.
- Prova con video/audio di riferimento M3 (non inclusa nello script).
- Poi: unione del ramo in `main` ed eventuale release. Le GitHub Actions non vanno eseguite fino al 9 gennaio
  (commit con `[skip ci]`, nessun tag).
- Idee successive: vedi `ROADMAP.md`.

## Tornare indietro

`git switch main` nella cartella del progetto, poi riavvia l'app.
