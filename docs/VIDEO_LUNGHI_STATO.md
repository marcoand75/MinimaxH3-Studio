# Durata estesa: stato del progetto e prove da fare (25 dicembre 2026)

## Stato

Fatto: nodi di continuazione e unione, pianificazione delle clip, coda con ripresa e rigenerazione, Prolunga, template a scene, Pass 2 a pezzi,
interfaccia IT/EN, API, documentazione. Il codice è sul ramo `claude/project-thread-rwn8d7` (che include `claude/project-thread-mzrq78`); `main` è invariato.

Verificato senza GPU: test Python e JS, nodi su ComfyUI 0.47 in CPU, flusso nel browser con motore simulato.

**Non verificato:** nessuna generazione con i modelli veri.

## Prove reali (le lanci tu)

1. Chiudi l'app e riaprila (i nodi nuovi si copiano da soli all'avvio del motore).
2. Per fare tutto con un solo comando (circa 11 ore; crea da sé i file di prova e pulisce lo Storico):

```
runtime\venv\Scripts\python tools\prove_complete.py --controlla
runtime\venv\Scripts\python tools\prove_complete.py --run all
```

   Rapporto e fogli di fotogrammi sono in `outputs\prove_complete\`. Rilanciato, rifà solo le prove non riuscite.
   Con un doppio clic su `prove.bat` si sceglie quante ore dedicare alla sessione, si mette in pausa e si vede cosa manca:
   i video lunghi riprendono dalle clip già fatte e in pausa la GPU viene liberata.
3. In alternativa, prove singole con file tuoi. Con l'app aperta, da `E:\PWA\MinimaxH3-Studio`, con il Python dell'app o qualunque Python 3:

```
python tools\test_video_lunghi.py
python tools\test_video_lunghi.py --dry-run all
python tools\test_video_lunghi.py --run A1,A2 --image C:\percorso\a.png
python tools\test_video_lunghi.py --run B,C,D --image C:\percorso\a.png --image2 C:\percorso\b.png
python tools\test_video_lunghi.py --run E --job <id del job C>
python tools\test_video_lunghi.py --run F,G --image C:\percorso\a.png --video C:\percorso\sorgente.mp4
python tools\test_video_lunghi.py --run P,S --image C:\percorso\a.png
python tools\test_video_lunghi.py --run M --image C:\percorso\a.png --video C:\percorso\sorgente.mp4 --audio C:\percorso\voce.wav
```

Parti da A1 e A2 (circa 1 ora): se le giunzioni non sono buone è inutile fare il resto. Totale circa 8 ore.
I tempi sono stime dai tuoi lavori precedenti (Superdraft, 0,25 MP) e possono variare anche del 50%.

## Cosa guardare

- A1 contro A2: a ogni giunzione scatti, cambi di colore o di volume. Il metodo migliore diventa quello predefinito.
- B: la prima immagine apre il video, la seconda lo chiude.
- C: nessuna frase ripetuta o persa, voce uguale fra le clip.
- D: le clip già fatte non vengono rifatte; dopo la rigenerazione quelle vecchie sono in `old\`.
- E: stessa durata del video originale, audio in sincrono, nessuno scatto ogni 10 secondi.
- F: movimento allineato al sorgente dopo ogni giunzione.
- G: quanto derivano colori, volto e voce.
- P: solo le clip nuove vengono calcolate; la giunzione con il vecchio finale non si deve notare.
- S: ogni scena mostra la sua azione, la battuta è solo nella seconda, stacco e continuazione al posto giusto.
- M: movimento e voce dei riferimenti rispettati in tutte le clip.
- In tutte: errori di memoria, in particolare con le ottimizzazioni H3 (attenzione sparsa) e la coda bloccata.

## Cosa manca

- Le prove qui sopra e le correzioni che ne escono.
- Continuare un video importato o un video normale: non hanno il latente salvato, quindi per ora non si può.
- Poi: unione del ramo in `main` ed eventuale release. Le GitHub Actions non vanno eseguite fino al 9 gennaio
  (commit con `[skip ci]`, nessun tag).
- Idee successive: vedi `ROADMAP.md`.

## Tornare indietro

`git switch main` nella cartella del progetto, poi riavvia l'app.
