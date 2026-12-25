"""Client OpenAI-compatible (OpenAPI) per Vision, Enhance testi, Prompt Director e Mermaid."""

from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional

import httpx


def _headers(api_key: str) -> Dict[str, str]:
    h = {"Content-Type": "application/json"}
    if (api_key or "").strip():
        h["Authorization"] = f"Bearer {api_key.strip()}"
    return h


def _clean_base(base_url: str) -> str:
    return (base_url or "http://localhost:11434/v1").strip().rstrip("/")


async def list_models(base_url: str, api_key: str = "", timeout_sec: float = 15.0) -> List[str]:
    """Interroga GET /models su un endpoint OpenAI-compatible."""
    url = f"{_clean_base(base_url)}/models"
    async with httpx.AsyncClient(timeout=timeout_sec) as client:
        r = await client.get(url, headers=_headers(api_key))
        r.raise_for_status()
        data = r.json()
    items = data.get("data") if isinstance(data, dict) else data
    if not isinstance(items, list):
        return []
    out: List[str] = []
    for it in items:
        if isinstance(it, dict) and it.get("id"):
            out.append(str(it["id"]))
        elif isinstance(it, str):
            out.append(it)
    return sorted(set(out))


async def chat_completion(
    base_url: str,
    api_key: str,
    model: str,
    messages: List[Dict[str, Any]],
    temperature: float = 0.4,
    max_tokens: int = 1200,
    timeout_sec: float = 60.0,
    strict_length: bool = False,
) -> str:
    """Esegue una chiamata POST /chat/completions restituendo il testo della risposta."""
    if not (model or "").strip():
        raise ValueError("Nessun modello LLM configurato per questo provider")
    url = f"{_clean_base(base_url)}/chat/completions"
    payload: Dict[str, Any] = {"model": model.strip(), "messages": messages}
    if _is_reasoning_model(model):
        # I modelli di ragionamento OpenAI (o1/o3/o4, gpt-5) rifiutano
        # max_tokens e temperature diverse dal default.
        payload["max_completion_tokens"] = max_tokens
    else:
        payload["temperature"] = temperature
        payload["max_tokens"] = max_tokens
    async with httpx.AsyncClient(timeout=timeout_sec) as client:
        r = await client.post(url, headers=_headers(api_key), json=payload)
        r.raise_for_status()
        data = r.json()
    choices = data.get("choices") or []
    if not choices:
        raise RuntimeError("Risposta LLM vuota (nessun choice)")
    msg = choices[0].get("message") or {}
    content = msg.get("content")
    if isinstance(content, list):
        text = "".join(str(p.get("text", "")) for p in content if isinstance(p, dict))
    else:
        text = str(content or "")
    text = strip_reasoning(text)
    if choices[0].get("finish_reason") == "length" and (strict_length or not text):
        # Testo troncato: un prompt H3 a meta' perde le ultime sezioni.
        raise RuntimeError(
            f"Risposta LLM troncata (limite di {max_tokens} token raggiunto): "
            "aumentare il limite o usare un modello con meno ragionamento"
        )
    if not text:
        raise RuntimeError("Risposta LLM vuota")
    return text


_THINK_RE = re.compile(r"<(think|thinking|reasoning)>.*?</\1>", re.IGNORECASE | re.DOTALL)


def strip_reasoning(text: str) -> str:
    """Rimuove i blocchi di ragionamento (<think>...</think>) dei modelli locali tipo Qwen3/DeepSeek-R1."""
    out = _THINK_RE.sub("", text or "")
    # Blocco aperto e mai chiuso: si tiene solo cio' che segue l'ultimo </think>.
    low = out.lower()
    if "</think>" in low:
        out = out[low.rfind("</think>") + len("</think>"):]
    return out.strip()


def _is_reasoning_model(model: str) -> bool:
    m = (model or "").strip().lower().split("/")[-1]
    return bool(re.match(r"^(o[1-9]|gpt-5)", m))


async def describe_image(
    provider: Dict[str, Any],
    image_data_url: str,
    role_hint: str,
    system_prompt: str,
) -> str:
    """Usa il vision_model del provider per descrivere un'immagine di riferimento."""
    model = provider.get("vision_model") or provider.get("chat_model") or ""
    messages = [
        {"role": "system", "content": system_prompt},
        {
            "role": "user",
            "content": [
                {
                    "type": "text",
                    "text": (
                        f"Role in video: {role_hint}. Describe concisely in English for MiniMax H3 video generation. "
                        "This description is used verbatim in the video prompt: describe only what is visible in this photo, "
                        "precisely and self-containedly."
                    ),
                },
                {"type": "image_url", "image_url": {"url": image_data_url}},
            ],
        },
    ]
    return await chat_completion(
        provider.get("base_url", ""),
        provider.get("api_key", ""),
        model,
        messages,
        temperature=0.3,
        max_tokens=500,
        timeout_sec=float(provider.get("timeout_sec") or 60.0),
    )


async def enhance_text(
    provider: Dict[str, Any],
    text: str,
    kind: str,
    system_prompt: str,
    context: str = "",
) -> str:
    """Migliora/espande un testo utente (azione, dialogo, descrizione, extra)."""
    model = provider.get("chat_model") or provider.get("vision_model") or ""
    # Il contesto arriva gia' strutturato (scena, setting, azione, descrizioni
    # delle immagini): viene presentato in blocchi separati cosi' il modello
    # distingue il testo da migliorare dai dati di riferimento.
    user_msg = (
        f"Field type: {kind}\n"
        f"--- Scene context (must stay consistent with the improved text) ---\n"
        f"{context or '(no additional context provided)'}\n"
        f"--- Text to improve ---\n{text}\n"
        f"--- End ---\n"
        "Return only the improved text."
    )
    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_msg},
    ]
    # Un prompt completo H3 richiede piu' token dei singoli campi.
    max_tokens = 2400 if kind == "prompt" else 500
    return await chat_completion(
        provider.get("base_url", ""),
        provider.get("api_key", ""),
        model,
        messages,
        temperature=0.5,
        max_tokens=max_tokens,
        strict_length=(kind == "prompt"),
        timeout_sec=float(provider.get("timeout_sec") or 60.0),
    )


async def compose_prompt_ai(
    provider: Dict[str, Any],
    spec: Dict[str, Any],
    system_prompt: str,
) -> str:
    """Genera il prompt Ref2VA a 6 sezioni usando il chat_model (o vision_model)."""
    model = provider.get("chat_model") or provider.get("vision_model") or ""
    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": json.dumps(spec, ensure_ascii=False, indent=2)},
    ]
    return await chat_completion(
        provider.get("base_url", ""),
        provider.get("api_key", ""),
        model,
        messages,
        temperature=0.4,
        max_tokens=2400,
        strict_length=True,
        timeout_sec=float(provider.get("timeout_sec") or 90.0),
    )


SPLIT_SCENES_PROMPT = (
    "You are a film editor. Split the user's story into consecutive scenes for one continuous video. "
    "Return ONLY a JSON object: {\"scenes\": [{\"sec\": number, \"transition\": \"cut\" or \"continue\", "
    "\"action\": string, \"speech\": string}]}.\n"
    "- Use as many scenes as the story needs, each at least 4 seconds, adding up to total_sec.\n"
    "- transition: how the scene starts. 'continue' if place and framing stay the same as in the previous scene, else 'cut'.\n"
    "- action: what is seen, in English, present tense, one or two short sentences that can be filmed. Refer to the reference "
    "images with their <Picture N> tags when they are listed in the context. Never repeat an action of an earlier scene.\n"
    "- speech: only words actually spoken aloud, in the user's language, short enough to be said within the scene "
    "(about 2 words per second); empty string if nobody speaks. Never invent dialogue that the story does not ask for."
)


def parse_scenes(text: str, total_sec: float = 0.0) -> List[Dict[str, Any]]:
    """Legge le scene dalla risposta del modello e ne adatta le durate al totale richiesto."""
    start, end = text.find("{"), text.rfind("}")
    try:
        raw = json.loads(text[start:end + 1]).get("scenes")
    except (ValueError, AttributeError):
        raw = None
    scenes = []
    for item in raw if isinstance(raw, list) else []:
        if not isinstance(item, dict) or not str(item.get("action") or "").strip():
            continue
        try:
            sec = min(600.0, max(4.0, float(item.get("sec") or 0)))
        except (TypeError, ValueError):
            sec = 8.0
        scenes.append({
            "sec": sec,
            "transition": "continue" if scenes and item.get("transition") == "continue" else "cut",
            "action": " ".join(str(item["action"]).split()),
            "speech": " ".join(str(item.get("speech") or "").split()),
        })
    if not scenes:
        raise ValueError("Il modello non ha restituito scene valide: riprova o usa un modello più capace")
    if total_sec > 0:
        ratio = total_sec / sum(s["sec"] for s in scenes)
        for s in scenes:
            s["sec"] = max(4.0, round(s["sec"] * ratio, 1))
    return scenes


async def split_scenes(provider: Dict[str, Any], story: str, total_sec: float, context: str = "") -> List[Dict[str, Any]]:
    """Divide un racconto in scene per il template "Video lungo a scene"."""
    user = json.dumps({"story": story, "total_sec": total_sec, "context": context}, ensure_ascii=False)
    text = await chat_completion(
        provider.get("base_url", ""),
        provider.get("api_key", ""),
        provider.get("chat_model") or provider.get("vision_model") or "",
        [{"role": "system", "content": SPLIT_SCENES_PROMPT}, {"role": "user", "content": user}],
        temperature=0.4,
        max_tokens=3000,
        strict_length=True,
        timeout_sec=float(provider.get("timeout_sec") or 90.0),
    )
    return parse_scenes(text, total_sec)


async def generate_mermaid(
    provider: Dict[str, Any],
    spec: Dict[str, Any],
    system_prompt: str,
) -> str:
    """Genera un diagramma Mermaid (flowchart LR) che riassume il flusso del video."""
    model = provider.get("chat_model") or provider.get("vision_model") or ""
    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": json.dumps(spec, ensure_ascii=False, indent=2)},
    ]
    raw = await chat_completion(
        provider.get("base_url", ""),
        provider.get("api_key", ""),
        model,
        messages,
        temperature=0.2,
        max_tokens=700,
        timeout_sec=float(provider.get("timeout_sec") or 60.0),
    )
    # Rimuove eventuali fence ```mermaid ... ```
    clean = raw.strip()
    if clean.startswith("```"):
        lines = clean.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        clean = "\n".join(lines).strip()
    return clean
