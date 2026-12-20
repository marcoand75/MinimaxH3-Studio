"""Test dell'integrazione AI (Step 115).

Verifica che alle chiamate AI arrivi il contesto completo della scena
(setting, camera, luci, stile, azione, dialogo e descrizioni delle immagini)
e che le descrizioni Vision per-foto vengano conservate e propagate agli slot.

Non richiedono rete: il trasporto HTTP e' simulato.
"""

from __future__ import annotations

import unittest
from typing import Any, Dict, List

import app.ai_client as ai_client
from app.ai_client import chat_completion, compose_prompt_ai, describe_image, enhance_text


class _FakeProvider:
    """Provider finto: registra le chiamate senza toccare la rete."""

    def __init__(self) -> None:
        self.calls: List[Dict[str, Any]] = []
        self.reply = "MOCK REPLY"

    async def __call__(
        self,
        base_url: str,
        api_key: str,
        model: str,
        messages: List[Dict[str, Any]],
        temperature: float = 0.4,
        max_tokens: int = 1200,
        timeout_sec: float = 60.0,
        strict_length: bool = False,
    ) -> str:
        self.calls.append(
            {
                "base_url": base_url,
                "api_key": api_key,
                "model": model,
                "messages": messages,
                "temperature": temperature,
                "max_tokens": max_tokens,
                "timeout_sec": timeout_sec,
            }
        )
        return self.reply

    @property
    def last_user_message(self) -> str:
        return self.calls[-1]["messages"][-1]["content"]

    @property
    def last_system_message(self) -> str:
        return self.calls[-1]["messages"][0]["content"]


def _provider() -> Dict[str, Any]:
    return {
        "base_url": "http://fake.local/v1",
        "api_key": "secret",
        "chat_model": "chat-model",
        "vision_model": "vision-model",
        "timeout_sec": 5,
    }


class AiContextTest(unittest.TestCase):
    """Il contesto passato all'AI deve contenere scena, setting e descrizioni."""

    def setUp(self) -> None:
        self.fake = _FakeProvider()
        self._orig = ai_client.chat_completion
        ai_client.chat_completion = self.fake
        self.addCleanup(lambda: setattr(ai_client, "chat_completion", self._orig))

    def test_enhance_text_includes_context_in_user_message(self) -> None:
        """Il contesto arriva all'AI, non solo il testo da migliorare."""
        context = (
            "tier: T1_subject_environment\n"
            "camera: push_in\n"
            "lighting: volumetric\n"
            "style: live_action\n"
            "action: the subject walks toward the camera\n"
            "reference images:\n"
            "- image 1 (character): Marco Presenter: uomo 35 anni con occhiali neri\n"
            "- image 2 (scene): Studio Moderno: banco in legno e luci fredde"
        )
        asyncio_run(
            enhance_text(_provider(), "walks fast", "action", "SYSTEM", context)
        )
        msg = self.fake.last_user_message
        self.assertIn("walks fast", msg)
        self.assertIn("camera: push_in", msg)
        self.assertIn("lighting: volumetric", msg)
        self.assertIn("style: live_action", msg)
        self.assertIn("the subject walks toward the camera", msg)
        self.assertIn("uomo 35 anni con occhiali neri", msg)
        self.assertIn("Studio Moderno", msg)
        # Il testo da migliorare e' distinto dal contesto.
        self.assertIn("Text to improve", msg)
        self.assertIn("Scene context", msg)

    def test_enhance_text_uses_chat_model(self) -> None:
        """Per il testo si usa il chat_model, non il vision_model."""
        asyncio_run(enhance_text(_provider(), "testo", "action", "SYSTEM", "ctx"))
        self.assertEqual(self.fake.calls[-1]["model"], "chat-model")

    def test_enhance_prompt_gets_more_tokens_than_a_field(self) -> None:
        """Un prompt completo H3 richiede piu' token di un singolo campo."""
        asyncio_run(enhance_text(_provider(), "testo", "action", "SYSTEM", "ctx"))
        field_tokens = self.fake.calls[-1]["max_tokens"]
        asyncio_run(enhance_text(_provider(), "testo", "prompt", "SYSTEM", "ctx"))
        prompt_tokens = self.fake.calls[-1]["max_tokens"]
        self.assertGreater(prompt_tokens, field_tokens)

    def test_enhance_text_without_context_still_works(self) -> None:
        """Il contesto vuoto non deve far fallire la chiamata."""
        asyncio_run(enhance_text(_provider(), "testo", "action", "SYSTEM", ""))
        self.assertIn("no additional context provided", self.fake.last_user_message)

    def test_describe_image_uses_vision_model_and_role(self) -> None:
        """La descrizione usa il vision_model e comunica il ruolo del soggetto."""
        asyncio_run(
            describe_image(_provider(), "data:image/png;base64,AAA", "prop", "SYSTEM")
        )
        call = self.fake.calls[-1]
        self.assertEqual(call["model"], "vision-model")
        content = call["messages"][-1]["content"]
        text_part = content[0]["text"]
        self.assertIn("Role in video: prop", text_part)
        self.assertIn("verbatim in the video prompt", text_part)
        self.assertEqual(content[1]["type"], "image_url")

    def test_compose_prompt_sends_spec_as_json(self) -> None:
        """La composizione riceve lo spec con scena, azione e descrizioni."""
        spec = {
            "tier": "T1_subject_environment",
            "scene": {"use": "reference", "camera": "push_in", "lighting": "volumetric"},
            "action": "entra e si siede",
            "refs": [{"index": 1, "role": "character", "description": "uomo con occhiali"}],
        }
        asyncio_run(compose_prompt_ai(_provider(), spec, "SYSTEM"))
        msg = self.fake.last_user_message
        self.assertIn("camera", msg)
        self.assertIn("entra e si siede", msg)
        self.assertIn("uomo con occhiali", msg)


class AiGuardTest(unittest.TestCase):
    """Le endpoint che generano contenuto sono subordinate ad AIMODE."""

    def _client(self):
        from fastapi.testclient import TestClient

        from app.main import app

        return TestClient(app)

    def test_content_endpoints_require_aimode(self) -> None:
        """Con AIMODE disattivato le chiamate AI di contenuto sono rifiutate."""
        from app.config import config_store

        original = config_store.data.ai.aimode
        config_store.data.ai.aimode = False
        self.addCleanup(lambda: setattr(config_store.data.ai, "aimode", original))
        client = self._client()
        for path, payload in (
            ("/api/v1/ai/describe-image", {"image": "data:image/png;base64,AAA"}),
            ("/api/v1/ai/enhance", {"text": "ciao"}),
            ("/api/v1/ai/compose-prompt", {"spec": {}}),
            ("/api/v1/ai/mermaid", {"spec": {}}),
        ):
            with self.subTest(path=path):
                r = client.post(path, json=payload)
                self.assertEqual(r.status_code, 400)
                self.assertIn("AIMODE", r.json()["detail"])

    def test_provider_test_endpoint_works_without_aimode(self) -> None:
        """'Testa connessione' resta utilizzabile a modo disattivato.

        E' la diagnostica usata per configurare il provider: se richiedesse
        AIMODE attivo non si potrebbe mai configurare il provider iniziale.
        """
        from app.config import config_store

        original = config_store.data.ai.aimode
        config_store.data.ai.aimode = False
        self.addCleanup(lambda: setattr(config_store.data.ai, "aimode", original))
        client = self._client()
        # Nessun endpoint reale: si verifica solo che la guardia non scatti.
        r = client.post("/api/v1/ai/test", json={"base_url": "http://127.0.0.1:1/v1"})
        self.assertNotEqual(r.status_code, 400)


class AiSystemPromptsTest(unittest.TestCase):
    """I prompt di sistema devono istruire l'AI a restare fedele al contesto."""

    def test_default_prompts_endpoint_returns_current_instructions(self) -> None:
        """L'endpoint dei default espone le istruzioni correnti.

        Il config salvato su disco conserva i prompt vecchi: senza questo
        endpoint i default aggiornati non raggiungerebbero mai un utente
        gia' configurato.
        """
        from fastapi.testclient import TestClient

        from app.main import app

        client = TestClient(app)
        r = client.get("/api/v1/ai/default-prompts")
        self.assertEqual(r.status_code, 200)
        prompts = r.json()["prompts"]
        self.assertIn("context", prompts["enhance_text"].lower())
        self.assertIn("never contradict", prompts["compose_ref2va"])
        self.assertIn("never invent", prompts["vision_describe"].lower())

    def test_enhance_prompt_mentions_context_and_sections(self) -> None:
        from app.config import AIPromptsConfig

        prompts = AIPromptsConfig()
        self.assertIn("context", prompts.enhance_text.lower())
        self.assertIn("6 required sections", prompts.enhance_text)
        self.assertIn("<Picture N>", prompts.enhance_text)

    def test_compose_prompt_mentions_scene_and_references(self) -> None:
        from app.config import AIPromptsConfig

        prompts = AIPromptsConfig()
        self.assertIn("never contradict", prompts.compose_ref2va)
        self.assertIn("reference images", prompts.compose_ref2va)
        # Regole ufficiali H3 e prompt Character Swap configurabile.
        self.assertIn("[reference generation]", prompts.compose_ref2va)
        self.assertIn("appears in [Shot 1]", prompts.compose_ref2va)
        self.assertIn("baseline_prompt", prompts.compose_ref2va)
        self.assertIn("Viggle Remake", prompts.compose_char_swap)

    def test_vision_prompt_forbids_inventing_details(self) -> None:
        from app.config import AIPromptsConfig

        prompts = AIPromptsConfig()
        self.assertIn("never invent", prompts.vision_describe.lower())


class AiClientRobustnessTest(unittest.TestCase):
    """Risposte dei provider: ragionamento, troncamento e modelli o*/gpt-5."""

    def _run(self, model: str, response: Dict[str, Any], **kw: Any):
        import httpx

        sent: Dict[str, Any] = {}

        def handler(request: httpx.Request) -> httpx.Response:
            import json as _json

            sent.update(_json.loads(request.content))
            return httpx.Response(200, json=response)

        orig = httpx.AsyncClient

        class _Client(orig):  # type: ignore[misc]
            def __init__(self, *a: Any, **k: Any) -> None:
                k["transport"] = httpx.MockTransport(handler)
                super().__init__(*a, **k)

        httpx.AsyncClient = _Client  # type: ignore[misc]
        try:
            out = asyncio_run(chat_completion("http://x/v1", "", model, [{"role": "user", "content": "hi"}], **kw))
        finally:
            httpx.AsyncClient = orig  # type: ignore[misc]
        return out, sent

    def test_think_block_is_removed(self) -> None:
        resp = {"choices": [{"message": {"content": "<think>ragiono...</think>\nsubject_definitions: ok"}, "finish_reason": "stop"}]}
        out, _ = self._run("qwen3:14b", resp)
        self.assertEqual(out, "subject_definitions: ok")

    def test_truncated_compose_raises(self) -> None:
        resp = {"choices": [{"message": {"content": "subject_definitions: met"}, "finish_reason": "length"}]}
        with self.assertRaises(RuntimeError):
            self._run("qwen3:14b", resp, strict_length=True)
        out, _ = self._run("qwen3:14b", resp)
        self.assertEqual(out, "subject_definitions: met")

    def test_reasoning_models_use_max_completion_tokens(self) -> None:
        resp = {"choices": [{"message": {"content": "ok"}, "finish_reason": "stop"}]}
        _, sent = self._run("gpt-5-mini", resp, max_tokens=900)
        self.assertEqual(sent.get("max_completion_tokens"), 900)
        self.assertNotIn("max_tokens", sent)
        self.assertNotIn("temperature", sent)
        _, sent2 = self._run("qwen2.5:14b", resp, max_tokens=900)
        self.assertEqual(sent2.get("max_tokens"), 900)
        self.assertIn("temperature", sent2)


def asyncio_run(coro):
    """Esegue una coroutine in un loop eventuale sincrono."""
    import asyncio

    return asyncio.run(coro)


if __name__ == "__main__":
    unittest.main()
