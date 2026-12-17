// Sincrono nel <head>: evita il lampo del tema sbagliato. Deve restare minimale.
// Prefisso progetto "h3_" (l'host marcoand75.github.io serve più siti).
(function () {
  var root = document.documentElement;
  var saved = null;
  try { saved = localStorage.getItem('h3_theme'); } catch (e) {}
  if (saved !== 'dark' && saved !== 'light') {
    saved = matchMedia('(prefers-color-scheme: light)').matches ? 'light' : 'dark';
  }
  root.dataset.theme = saved;
  root.classList.add('js');
})();