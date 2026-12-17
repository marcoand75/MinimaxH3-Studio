"""Regressioni per splash e menu desktop (Step 111).

Le schermate di avvio devono usare gli stessi token del design system
dell'app, invece di una tavolozza propria, e rispettare tema e lingua
salvati dall'utente.
"""
from __future__ import annotations

import unittest
from pathlib import Path

import app.desktop as app_desktop
from app.desktop import MENU_HTML, SPLASH_CSS, SPLASH_HTML


class DesktopSplashTest(unittest.TestCase):
    def test_css_is_valid_and_has_single_braces(self) -> None:
        """Il CSS condiviso non e' una f-string: le graffe devono restare singole."""
        self.assertNotIn("{{", SPLASH_CSS)
        self.assertNotIn("}}", SPLASH_CSS)
        self.assertIn(":root {", SPLASH_CSS)
        self.assertIn("@keyframes slide {", SPLASH_CSS)

    def test_splash_uses_design_system_tokens(self) -> None:
        """Sfondo, superfici, testo e accento coincidono con il design system."""
        for token in ("--bg-canvas:#0e121a", "--bg-surface-1:#141a26", "--bg-surface-3:#232c40",
                      "--text-primary:#f1f5f9", "--text-secondary:#94a3b8", "--text-muted:#64748b",
                      "--accent-primary:#6366f1", "--accent-cyan:#06b6d4"):
            self.assertIn(token, SPLASH_HTML)
        self.assertIn("background:var(--bg-canvas)", SPLASH_HTML)
        self.assertIn("color:var(--text-primary)", SPLASH_HTML)
        # La vecchia tavolozza (#090b10, #0f131c, #161b28) non deve tornare.
        self.assertNotIn("background:#090b10", SPLASH_HTML)
        self.assertNotIn("background:#0f131c", SPLASH_HTML)

    def test_menu_shares_tokens_and_components(self) -> None:
        """Il menu riusa lo stesso CSS e presenta card e bottoni coerenti con l'app."""
        self.assertIn("--bg-canvas:#0e121a", MENU_HTML)
        self.assertIn("background:var(--bg-surface-1)", MENU_HTML)
        self.assertIn("border-radius:var(--radius-lg)", MENU_HTML)
        self.assertIn("box-shadow:var(--shadow-card)", MENU_HTML)
        self.assertIn("border:1px solid var(--border-default)", MENU_HTML)
        self.assertIn("background:var(--accent-grad)", MENU_HTML)
        self.assertNotIn("background:#090b10", MENU_HTML)

    def test_no_double_braces_in_rendered_html(self) -> None:
        """Le f-string devono produrre CSS valido, senza graffe raddoppiate."""
        for name, html in (("splash", SPLASH_HTML), ("menu", MENU_HTML)):
            with self.subTest(page=name):
                self.assertNotIn("{{", html)
                self.assertNotIn("}}", html)

    def test_splash_and_menu_respect_saved_theme(self) -> None:
        """Entrambe le schermate leggono h3-theme e definiscono la variante chiara."""
        for name, html in (("splash", SPLASH_HTML), ("menu", MENU_HTML)):
            with self.subTest(page=name):
                self.assertIn('[data-theme="light"]', html)
                self.assertIn("localStorage.getItem('h3-theme')", html)
                self.assertIn("--bg-canvas:#f4f6fa", html)

    def test_menu_describes_the_current_six_steps(self) -> None:
        """Il testo guida elenca i 6 passaggi reali, non il vecchio flusso con Genera."""
        self.assertIn("Parametri, Stile, Review", MENU_HTML)
        self.assertNotIn("Review, Genera", MENU_HTML)

    def test_menu_translates_all_actions_in_english(self) -> None:
        """Anche il pulsante libreria ha la traduzione inglese."""
        self.assertIn("document.getElementById('lbl-library').textContent = 'Manage Avatars / Objects';", MENU_HTML)
        self.assertIn("document.getElementById('lbl-start').textContent = 'Start Studio';", MENU_HTML)
        self.assertIn("document.getElementById('lbl-manage').textContent = 'Configure / Manage';", MENU_HTML)

    def test_reduced_motion_is_respected(self) -> None:
        """Le animazioni si disattivano se l'utente preferisce movimento ridotto."""
        for name, html in (("splash", SPLASH_HTML), ("menu", MENU_HTML)):
            with self.subTest(page=name):
                self.assertIn("prefers-reduced-motion: reduce", html)

    def test_splash_is_served_over_http(self) -> None:
        """Lo splash deve essere servito via HTTP, non con NavigateToString.

        Con ``html=SPLASH_HTML`` pywebview usa l'origine ``about:blank``, dove
        ``localStorage`` non e' accessibile: il tema e la lingua salvati
        dall'utente non venivano applicati e lo splash restava sempre scuro.
        """
        from app.main import app

        routes = {getattr(r, "path", "") for r in app.routes}
        self.assertIn("/splash", routes)

    def test_desktop_window_loads_splash_from_url(self) -> None:
        """La finestra desktop carica lo splash via URL (stessa origine del menu)."""
        source = Path(app_desktop.__file__).read_text(encoding="utf-8")
        self.assertIn('splash_url = f"http://127.0.0.1:{port}/splash"', source)
        self.assertIn("url=splash_url,", source)
        self.assertNotIn("html=SPLASH_HTML,", source)


if __name__ == "__main__":
    unittest.main()
