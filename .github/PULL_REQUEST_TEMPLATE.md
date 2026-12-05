<!--
  Pull request template / Modello di pull request.
  Keep it short: the checklist is what matters.
-->

## What / Cosa

<!-- One or two sentences: cosa cambia e perché. / What changes and why. -->

## Type / Tipo

- [ ] Bug fix
- [ ] New feature / Nuova funzionalità
- [ ] Documentation / Documentazione
- [ ] Build, CI or packaging / Build, CI o packaging
- [ ] Refactoring

## Checklist / Controlli

- [ ] `py -m compileall app tests` succeeds / compila senza errori
- [ ] `py tests/test_graph_offline.py` passes (37 check) / i test passano
- [ ] `config.json` e `app/templates/h3_ref2va_api.json` sono JSON validi / valid JSON
- [ ] Documentazione aggiornata (README IT/EN, docs/, CHANGELOG.md)
- [ ] Nessun segreto, percorso personale, IP o file modello nel diff / no secrets, personal paths or model files in the diff
- [ ] Nuovo comportamento pubblico documentato in `docs/API.md`