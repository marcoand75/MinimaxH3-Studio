# Security policy / Politica di sicurezza

## Segnalare una vulnerabilità / Reporting a vulnerability

**Non aprire una issue pubblica per un problema di sicurezza.**
**Do not open a public issue for a security problem.**

Usa la segnalazione privata di GitHub: **Security → Report a vulnerability** su
<https://github.com/marcoand75/MiniMaxH3-Studio>, oppure scrivi al manutentore
tramite la pagina Security Advisory del repository. / Use GitHub's private
reporting (**Security → Report a vulnerability**), or contact the maintainer
through the repository's Security Advisory page.

Includi: componente interessato, passi per riprodurre, impatto, versione o commit
testato. / Please include: the affected component, the steps to reproduce, the
impact, and the version or commit you tested.

Attenditi un riscontro entro pochi giorni e una correzione (o un piano di
mitigazione) una volta confermata la segnalazione. / You can expect an
acknowledgement within a few days and a fix or a mitigation plan once the report
is confirmed.

## Modello di sicurezza del server / Server security model

- **Rete:** l'orchestratore è progettato per LAN privata (`network.host` di
  default `0.0.0.0`). Esporlo su Internet è sconsigliato.
- **Autenticazione:** `network.api_key` (vuoto = accesso libero). Se impostata,
  tutti gli endpoint REST richiedono l'header `X-API-Key`. Il WebSocket
  `/ws/events` **non** è autenticato: non esporre la porta senza proxy che
  gestisca l'accesso.
- **Motore isolato:** il motore ComfyUI ascolta solo su loopback
  (`127.0.0.1:8188`) e non è mai esposto in LAN.
- **Esecuzione:** il motore gira in un Windows Job Object con
  `KILL_ON_JOB_CLOSE`: nessun processo orfano, rilascio VRAM anche al crash.
- **Accesso al filesystem:** `PUT /api/v1/models/assets` accetta un percorso
  arbitrario (è uno strumento di amministrazione locale): proteggere l'API Key.
- **Dati:** nessun dato personale in output; il log motore e i job restano in
  `data/state.db` (SQLite locale).
- **Segreti:** nessuna credenziale è memorizzata nel codice o in `config.json`
  versionato; l'API Key vive solo nel `config.json` locale (gitignorato per le
  installazioni portabili).

## Versioni supportate / Supported versions

Solo l'ultima release riceve correzioni di sicurezza.