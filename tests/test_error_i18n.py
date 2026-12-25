"""Messaggi d'errore del backend: italiano di base, inglese con X-UI-Lang: en."""

import ast
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.error_i18n import MESSAGES, to_english, translate_detail  # noqa: E402


def _sample(node):
    """Testo del messaggio, con «X» al posto delle parti variabili."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        return "".join(v.value if isinstance(v, ast.Constant) else "X" for v in node.values)
    if isinstance(node, ast.Dict):
        for key, value in zip(node.keys, node.values):
            if isinstance(key, ast.Constant) and key.value == "message":
                return _sample(value)
    return None


class ErrorI18nTest(unittest.TestCase):
    def test_every_http_message_is_translated(self):
        tree = ast.parse((ROOT / "app" / "main.py").read_text(encoding="utf-8"))
        found, missing = 0, []
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "HTTPException":
                for kw in node.keywords:
                    text = _sample(kw.value) if kw.arg == "detail" else None
                    if text:
                        found += 1
                        if to_english(text) == text:
                            missing.append(f"riga {node.lineno}: {text}")
        self.assertGreater(found, 50)
        self.assertEqual(missing, [])

    def test_job_errors_and_warnings_are_translated(self):
        """Errori e avvisi che finiscono nei job: la UI li traduce con la stessa tabella."""
        found, missing = 0, []
        for name in ("workflow_builder", "long_video", "main", "comfy_client", "supervisor", "optional_nodes"):
            tree = ast.parse((ROOT / "app" / f"{name}.py").read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                call = node.exc if isinstance(node, ast.Raise) else node
                if not isinstance(call, ast.Call) or not call.args:
                    continue
                func = call.func
                kind = getattr(func, "id", "") or getattr(func, "attr", "")
                raised = isinstance(node, ast.Raise) and kind in ("RuntimeError", "ValueError", "LongVideoError", "FileNotFoundError")
                warned = kind == "append" and "warnings" in ast.unparse(func)
                text = _sample(call.args[0]) if raised or warned else None
                if text and name != "optional_nodes" and not text.startswith("ComfyUI /prompt"):
                    found += 1
                    if to_english(text) == text:
                        missing.append(f"{name}:{node.lineno}: {text}")
        self.assertGreater(found, 45)
        self.assertEqual(missing, [])

    def test_placeholders_match(self):
        import re
        for it, en in MESSAGES.items():
            self.assertEqual(set(re.findall(r"\{(\w+)\}", it)), set(re.findall(r"\{(\w+)\}", en)), it)

    def test_values_nested_and_unknown(self):
        self.assertEqual(to_english("Slot non valido: unet"), "Invalid slot: unet")
        self.assertEqual(to_english("Errore AI Vision: Risposta LLM vuota"), "AI Vision error: Empty LLM response")
        self.assertEqual(to_english("Connessione LLM fallita: a {b} \\1"), "LLM connection failed: a {b} \\1")
        self.assertEqual(to_english("altro"), "altro")
        self.assertEqual(
            translate_detail({"message": "File di riferimento non più disponibili", "missing": ["a"]}),
            {"message": "Reference files are no longer available", "missing": ["a"]},
        )

    def test_http_language(self):
        from fastapi.testclient import TestClient
        from app.config import config_store
        from app.main import app

        client = TestClient(app)  # senza "with": lifespan e motore non partono
        key = config_store.data.network.api_key
        base = {"X-API-Key": key} if key else {}
        url = "/api/v1/jobs/inesistente"
        for headers, expected in ((base, "Job non trovato"), ({**base, "X-UI-Lang": "en"}, "Job not found")):
            res = client.get(url, headers=headers)
            self.assertEqual((res.status_code, res.json()["detail"]), (404, expected))


if __name__ == "__main__":
    unittest.main()
