# MiniMax H3 Studio — sito di progetto

Sito statico bilingue (IT/EN) del progetto **MiniMax H3 Studio & API Server**,
realizzato secondo lo standard `SITE_STANDARD.md` v2.1 condiviso con l'ecosistema
di `marcoand75.github.io`.

- **Nessun build step**: solo HTML + CSS + JS via `<script type="module">`.
- **Bilingue**: contenuto con coppie `.it`/`.en`, chrome con `data-i18n`.
- **Tema** chiaro/scuro con `localStorage` prefisso `h3_`.
- **Pubblicazione**: GitHub Pages (repo `marcoand75/MinimaxH3-Studio`).

## Sviluppo locale

```powershell
py -m http.server 8765 --directory web
# poi apri http://127.0.0.1:8765/
```

I moduli ES richiedono un server HTTP (non `file://`).

## Struttura

```
web/
├── index.html          home user-oriented (GPU + 6 passi + screenshot)
├── download.html       download (pulsanti release, link da definire)
├── api.html            riferimento REST/WebSocket
├── architecture.html   componenti, flusso dati, lifecycle
├── models.html         5 slot modello
├── install.html        setup, portable, aggiornamento
├── docs.html           indice documentazione
├── 404.html
├── robots.txt · sitemap.xml · site.config.json
└── assets/             style.css · site.js · i18n.js · theme-init.js · favicon.svg · img/
```

## Analytics

Gli ID GTM/GA4 in `site.config.json` e nello snippet `<head>` sono **mock**
(`GTM-MOCK000` / `G-MOCK000000`): sostituire con i container reali al termine.