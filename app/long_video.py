"""Video lunghi ("Durata estesa"): pianificazione, prompt per clip, grafi e manifest su disco.

Un video lungo e' una catena di clip che rispettano il limite di frame della fascia VRAM. Ogni clip parte
dagli ultimi ``context_frames`` della precedente, copiati direttamente nei latenti (nodo ``H3ChainContinue``
in ``app/custom_nodes/h3_long_video``), e il video finale si ottiene dai latenti salvati, con una sola codifica.

Il modulo non modifica il grafo normale: riceve un grafo gia' costruito da ``H3WorkflowBuilder`` e aggiunge
i nodi 180-181; unione e Pass 2 a pezzi usano grafi propri. Con la durata estesa spenta nulla di questo file viene eseguito.

File di ogni video, dentro la cartella output::

    long_videos/<job_id>/manifest.json
    long_videos/<job_id>/clips/clip_001.mp4        clip parziali, visibili una per una
    long_videos/<job_id>/latents/clip_001.safetensors
    long_videos/<job_id>/old/...                   versioni sostituite da una rigenerazione
"""

import copy
import json
import math
import os
import random
import re
import shutil
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from app.workflow_builder import compute_h3_char_swap_frames, compute_h3_frame_length

FPS = 24
BLOCK = 17
CONTEXT_FRAMES = 39          # 1,625 s: 12 latenti video e 65 latenti audio esatti
MAX_CLIP_FRAMES = 345        # la durata piu' lunga in cui video e audio cadono sulla stessa griglia
MIN_CLIP_FRAMES = 90
MANIFEST_VERSION = 1
ROOT_DIR = "long_videos"
REQUIRED_NODES = ("H3ChainContinue", "H3ChainSaveLatent", "H3ChainAssemble")

NODE_CONTINUE = "180"
NODE_SAVE_LATENT = "181"
NODE_VAE, NODE_AUDIO_VAE, NODE_ASSEMBLE, NODE_CONCAT = "185", "186", "187", "188"


class LongVideoError(ValueError):
    """Errore mostrato all'utente cosi' com'e'."""


# ------------------------------------------------------------------ richiesta

def is_extended(overrides: Optional[Dict[str, Any]]) -> bool:
    ov = overrides or {}
    return str(ov.get("duration_mode") or "").strip().lower() == "extended"


def requested_seconds(overrides: Dict[str, Any]) -> float:
    ext = overrides.get("extended") or {}
    try:
        return float(ext.get("total_sec") or overrides.get("duration_sec") or 0)
    except (TypeError, ValueError):
        raise LongVideoError("Durata estesa non valida.")


def clip_frame_limit(cfg: Any, vram_gb: float, overrides: Dict[str, Any]) -> int:
    """Frame massimi per clip: fascia VRAM, ridotti dall'utente se vuole."""
    vram = float(vram_gb or 8)
    tier_key = "6gb" if vram <= 6.5 else ("8gb" if vram <= 11.5 else "16gb")
    spec = (getattr(cfg, "vram_tiers", {}) or {}).get(tier_key)
    limit = int(getattr(spec, "max_frames", 0) or 0) or MAX_CLIP_FRAMES
    if str(overrides.get("arch_mode") or "") == "char_swap":
        limit = max(limit, 124)
    limit = min(limit, MAX_CLIP_FRAMES)
    wanted = (overrides.get("extended") or {}).get("max_clip_frames")
    if wanted:
        try:
            limit = min(limit, int(wanted))
        except (TypeError, ValueError):
            raise LongVideoError("Lunghezza massima delle clip non valida.")
    return max(MIN_CLIP_FRAMES, (limit - 5) // BLOCK * BLOCK + 5)


# ------------------------------------------------------------- pianificazione

def plan_clips(
    total_sec: float,
    max_clip_frames: int,
    context_frames: int = CONTEXT_FRAMES,
    cuts: Optional[List[int]] = None,
    source_frames: Optional[int] = None,
) -> Dict[str, Any]:
    """Divide la durata in clip di lunghezza simile (nessuna clip finale minuscola).

    ``cuts``: indici (da 0) delle clip che iniziano con uno stacco invece che dalla coda precedente.
    ``source_frames``: frame disponibili a 24 fps nel video sorgente (Character Swap); non si superano mai.
    """
    if not math.isfinite(total_sec) or total_sec <= 0:
        raise LongVideoError("Indica una durata totale maggiore di zero.")
    if (context_frames - 5) % BLOCK or context_frames < 5:
        raise LongVideoError("La sovrapposizione deve essere 17n+5 frame.")
    limit = (int(max_clip_frames) - 5) // BLOCK * BLOCK + 5
    if limit < context_frames + BLOCK:
        raise LongVideoError("Clip troppo corte per la sovrapposizione scelta.")
    total = compute_h3_frame_length(total_sec, FPS)
    if source_frames is not None and total > source_frames:
        total = (int(source_frames) - 5) // BLOCK * BLOCK + 5
    if total < 5:
        raise LongVideoError("Video sorgente troppo corto.")

    blocks_total = (total - 5) // BLOCK
    max_blocks = (limit - 5) // BLOCK
    lost = (context_frames - 5) // BLOCK          # blocchi persi a ogni sovrapposizione
    count = 1
    if blocks_total > max_blocks:
        count += math.ceil((blocks_total - max_blocks) / (max_blocks - lost))
    share, extra = divmod(blocks_total + lost * (count - 1), count)
    cut_set = {int(c) for c in (cuts or []) if 0 < int(c) < count}

    clips: List[Dict[str, Any]] = []
    end = 0
    for i in range(count):
        blocks = share + (1 if i < extra else 0)
        overlap = context_frames if i and i not in cut_set else 0
        if i in cut_set:
            # senza sovrapposizione bastano i blocchi nuovi: stessa scaletta, al massimo 5 frame in piu'
            blocks -= lost
            blocks = max(blocks, (MIN_CLIP_FRAMES - 5) // BLOCK)
        frames = blocks * BLOCK + 5
        start = end - overlap
        end = start + frames
        clips.append({
            "index": i,
            "frames": frames,
            "start_frame": start,
            "overlap": overlap,
            "new_frames": frames - overlap,
            "transition": "cut" if i in cut_set else ("start" if i == 0 else "continue"),
            "start_sec": round((start + overlap) / FPS, 3),
            "end_sec": round(end / FPS, 3),
        })
    if source_frames is not None:
        while len(clips) > 1 and clips[-1]["start_frame"] + clips[-1]["frames"] > source_frames:
            last = clips[-1]
            if last["frames"] - BLOCK >= max(MIN_CLIP_FRAMES, last["overlap"] + BLOCK):
                last["frames"] -= BLOCK
                last["new_frames"] -= BLOCK
                last["end_sec"] = round((last["start_frame"] + last["frames"]) / FPS, 3)
            else:
                clips.pop()
    return _plan_result(clips, context_frames, limit)


def _plan_result(clips: List[Dict[str, Any]], context_frames: int, limit: int) -> Dict[str, Any]:
    end = clips[-1]["start_frame"] + clips[-1]["frames"]
    sampled = sum(c["frames"] for c in clips)
    return {
        "clips": clips,
        "total_frames": end,
        "total_sec": round(end / FPS, 3),
        "sampled_frames": sampled,
        "overhead_pct": round(100.0 * (sampled - end) / end, 1),
        "context_frames": context_frames,
        "max_clip_frames": limit,
    }


def append_clips(
    clips: List[Dict[str, Any]],
    seconds: float,
    max_clip_frames: int,
    context_frames: int = CONTEXT_FRAMES,
    transition: str = "continue",
    source_frames: Optional[int] = None,
) -> List[Dict[str, Any]]:
    """Clip da accodare a una catena esistente per ``seconds`` secondi in piu'; quelle esistenti non cambiano."""
    if not math.isfinite(seconds) or seconds <= 0:
        raise LongVideoError("Indica una durata maggiore di zero.")
    lost = (context_frames - 5) // BLOCK
    max_blocks = (int(max_clip_frames) - 5) // BLOCK
    if max_blocks <= lost:
        raise LongVideoError("Clip troppo corte per la sovrapposizione scelta.")
    cut = transition == "cut"
    end = clips[-1]["start_frame"] + clips[-1]["frames"]
    min_blocks = (MIN_CLIP_FRAMES - 5) // BLOCK - (0 if cut else lost)
    blocks_new = max(min_blocks, int(round(seconds * FPS / BLOCK)))
    if source_frames is not None:
        room = (int(source_frames) - end) // BLOCK
        if room < min_blocks:
            raise LongVideoError("Il video sorgente è già stato usato tutto: non c'è altro movimento da seguire.")
        blocks_new = min(blocks_new, room)
    if cut:
        count = 1 + max(0, math.ceil((blocks_new - max_blocks) / (max_blocks - lost)))
        sampled = blocks_new + lost * (count - 1)
    else:
        count = math.ceil(blocks_new / (max_blocks - lost))
        sampled = blocks_new + lost * count
    share, extra = divmod(sampled, count)
    out: List[Dict[str, Any]] = []
    for i in range(count):
        frames = (share + (1 if i < extra else 0)) * BLOCK + 5
        overlap = 0 if cut and i == 0 else context_frames
        start = end - overlap
        end = start + frames
        out.append({
            "index": len(clips) + i,
            "frames": frames,
            "start_frame": start,
            "overlap": overlap,
            "new_frames": frames - overlap,
            "transition": "continue" if overlap else "cut",
            "start_sec": round((start + overlap) / FPS, 3),
            "end_sec": round(end / FPS, 3),
        })
    return out


def scenes_of(overrides: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Elenco scene del template "Video lungo a scene"; vuoto negli altri casi."""
    scenes = (overrides.get("extended") or {}).get("scenes")
    if not isinstance(scenes, list) or str(overrides.get("arch_mode") or "") == "char_swap":
        return []
    return [s for s in scenes if isinstance(s, dict)]


def plan_scenes(scenes: List[Dict[str, Any]], max_clip_frames: int, context_frames: int = CONTEXT_FRAMES) -> Dict[str, Any]:
    """Ogni scena ha la sua durata e diventa una o piu' clip; fra due scene c'e' uno stacco o una continuazione."""
    clips: List[Dict[str, Any]] = []
    limit = max_clip_frames
    for i, scene in enumerate(scenes):
        try:
            seconds = float(scene.get("sec") or 0)
        except (TypeError, ValueError):
            seconds = 0.0
        if not math.isfinite(seconds) or seconds <= 0:
            raise LongVideoError(f"Scena {i + 1}: indica una durata maggiore di zero.")
        if not clips:
            plan = plan_clips(max(seconds, MIN_CLIP_FRAMES / FPS), max_clip_frames, context_frames)
            new, limit = plan["clips"], plan["max_clip_frames"]
        else:
            new = append_clips(clips, seconds, max_clip_frames, context_frames,
                               "continue" if scene.get("transition") == "continue" else "cut")
        clips.extend({**c, "scene": i} for c in new)
    return _plan_result(clips, context_frames, limit)


def cuts_from_segments(segments: Any) -> List[int]:
    if not isinstance(segments, list):
        return []
    return [i for i, s in enumerate(segments) if i and isinstance(s, dict) and s.get("transition") == "cut"]


def plan_for_job(cfg: Any, vram_gb: float, overrides: Dict[str, Any]) -> Dict[str, Any]:
    ext = overrides.get("extended") or {}
    lv = getattr(cfg, "long_video", None)
    context = int(ext.get("context_frames") or getattr(lv, "context_frames", CONTEXT_FRAMES))
    scenes = scenes_of(overrides)
    if scenes:
        return plan_scenes(scenes, clip_frame_limit(cfg, vram_gb, overrides), context)
    source_frames = None
    if str(overrides.get("arch_mode") or "") == "char_swap":
        source_frames = int(overrides.get("video_frames_24fps") or 0)
        if source_frames < MIN_CLIP_FRAMES:
            raise LongVideoError("Il video sorgente per Character Swap deve durare almeno 3.75 secondi (90 frame a 24 fps).")
    plan = plan_clips(
        requested_seconds(overrides),
        clip_frame_limit(cfg, vram_gb, overrides),
        context,
        cuts_from_segments(ext.get("segments")),
        source_frames,
    )
    if source_frames is not None and plan["clips"][0]["frames"] < MIN_CLIP_FRAMES:
        plan["clips"][0]["frames"] = plan["clips"][0]["new_frames"] = compute_h3_char_swap_frames(MIN_CLIP_FRAMES)
        plan["total_frames"] = plan["clips"][0]["frames"]
    return plan


# ------------------------------------------------------------- prompt per clip

_SECTION_RE = re.compile(
    r"^(subject_definitions|summary|retention_analysis|detailed_description|integrated_multimodal_description"
    r"|overall_soundscape|non_diegetic_music):", re.M)
_SHOT_RE = re.compile(r"\[Shot\s*(\d+)\]\s*", re.I)
_TIME = r"(\d{1,3}):(\d{2}(?:\.\d{1,3})?)"
_AT_RE = re.compile(rf"^At\s+{_TIME}\s*,?\s*", re.I)
_RANGE_RE = re.compile(rf"^At\s+{_TIME}\s+to\s+{_TIME}\s*,?\s*", re.I)
_DIALOGUE_RE = re.compile(r"<d>(.*?)</d>", re.S)
_SENTENCE_RE = re.compile(r"[^.!?…。！？]+(?:[.!?…。！？]+[\"'»”)]*|$)\s*", re.S)

CONTINUE_NOTE = (
    "This clip continues the previous one with no cut: its opening moments are already given. Keep the same "
    "position, framing, light, colours and voice, and move the action forward without restarting it."
)


def _sec(mm: str, ss: str) -> float:
    return int(mm) * 60 + float(ss)


def _fmt(sec: float) -> str:
    ms = max(0, int(round(sec * 1000)))
    return f"{ms // 60000:02d}:{ms % 60000 / 1000:06.3f}"


def split_sentences(text: str, weights: List[float]) -> List[str]:
    """Distribuisce le frasi, in ordine, in proporzione al tempo di ogni clip."""
    parts = [m.group(0).strip() for m in _SENTENCE_RE.finditer(text or "") if m.group(0).strip()]
    out: List[List[str]] = [[] for _ in weights]
    size = sum(len(p) for p in parts) or 1
    total = sum(weights) or 1
    bounds, acc = [], 0.0
    for w in weights:
        acc += w / total
        bounds.append(acc)
    done = 0
    for p in parts:
        mid = (done + len(p) / 2) / size
        k = next((i for i, b in enumerate(bounds) if mid <= b + 1e-9), len(weights) - 1)
        out[k].append(p)
        done += len(p)
    return [" ".join(x) for x in out]


def _split_sections(prompt: str) -> Tuple[str, str, str]:
    """(prima, corpo della descrizione, dopo); corpo vuoto se il prompt non ha sezioni H3."""
    marks = list(_SECTION_RE.finditer(prompt))
    for i, m in enumerate(marks):
        if m.group(1) in ("detailed_description", "integrated_multimodal_description"):
            end = marks[i + 1].start() if i + 1 < len(marks) else len(prompt)
            return prompt[:m.end()], prompt[m.end():end], prompt[end:]
    return "", prompt, ""


def split_prompt(prompt: str, clips: List[Dict[str, Any]], m1: str = "none") -> List[str]:
    """Un prompt per clip: stesse sezioni, solo le inquadrature, i testi e le battute di quel tratto.

    I tempi di ogni prompt ripartono da zero all'inizio della clip (sovrapposizione compresa).
    """
    if len(clips) == 1:
        return [prompt]
    head, body, tail = _split_sections(prompt)
    lines = [ln.strip() for ln in re.sub(r"\s*(?=\[Shot\s*\d+\]\s)", "\n", body).split("\n") if ln.strip()]
    total = float(clips[-1]["end_sec"])

    shots: List[Dict[str, Any]] = []
    rest: List[Tuple[str, float, float, str]] = []   # (tipo, inizio, fine, testo)
    for ln in lines:
        sm = _SHOT_RE.match(ln)
        if sm:
            text = ln[sm.end():]
            at = _AT_RE.match(text)
            shots.append({"at": _sec(*at.groups()) if at else None, "text": text[at.end():] if at else text})
            continue
        if ln.startswith("Keyframe anchor:"):
            continue
        rm = _RANGE_RE.match(ln)
        if rm:
            g = rm.groups()
            rest.append(("range", _sec(g[0], g[1]), _sec(g[2], g[3]), ln[rm.end():]))
            continue
        am = _AT_RE.match(ln)
        if am:
            rest.append(("at", _sec(*am.groups()), 0.0, ln[am.end():]))
            continue
        rest.append(("all", 0.0, 0.0, ln))
    if shots:
        shots[0]["at"] = 0.0
        if any(s["at"] is None for s in shots):
            for i, s in enumerate(shots):
                s["at"] = total * i / len(shots)

    weights = [float(c["new_frames"]) for c in clips]

    def spread_dialogue(text: str) -> List[str]:
        """Battute divise fra le clip; il resto della frase resta uguale."""
        found = _DIALOGUE_RE.findall(text)
        if not found:
            return [text] * len(clips)
        shares = [split_sentences(d, weights) for d in found]
        out = []
        for k in range(len(clips)):
            it = iter(s[k] for s in shares)
            if not any(s[k] for s in shares):
                out.append("")
                continue
            out.append(_DIALOGUE_RE.sub(lambda _m: (lambda d: f"<d>{d}</d>" if d else "")(next(it)), text))
        return out

    spread_rest = [spread_dialogue(r[3]) if r[0] == "all" else [r[3]] * len(clips) for r in rest]
    has_speech = "<d>" in body
    result = []
    for k, clip in enumerate(clips):
        lo, hi = float(clip["start_sec"]), float(clip["end_sec"])
        origin = clip["start_frame"] / FPS
        out: List[str] = []
        active = []
        for i, s in enumerate(shots):
            end = shots[i + 1]["at"] if i + 1 < len(shots) else total
            if s["at"] < hi - 0.25 and (end > lo + 0.25 or i + 1 == len(shots)):
                active.append(s)
        for n, s in enumerate(active or shots[-1:]):
            text = s["text"]
            if "<d>" in text:
                inside = [c for c in clips if s["at"] < c["end_sec"] - 0.25
                          and (shots.index(s) + 1 == len(shots) or shots[shots.index(s) + 1]["at"] > c["start_sec"] + 0.25)]
                w = [float(c["new_frames"]) for c in inside] or [1.0]
                pos = inside.index(clip) if clip in inside else 0
                text = _DIALOGUE_RE.sub(lambda m: (lambda d: f"<d>{d}</d>" if d else "")(split_sentences(m.group(1), w)[pos]), text)
            stamp = f"At {_fmt(s['at'] - origin)}, " if n and s["at"] > origin else ""
            note = f" {CONTINUE_NOTE}" if n == 0 and clip["transition"] == "continue" else ""
            out.append(f"[Shot {n + 1}] {stamp}{text}{note}")
        if not shots and clip["transition"] == "continue":
            out.append(CONTINUE_NOTE)
        for (kind, t0, t1, _), texts in zip(rest, spread_rest):
            text = texts[k]
            if kind == "all" and text:
                out.append(text)
            elif kind == "at" and lo <= t0 < hi:
                out.append(f"At {_fmt(t0 - origin)}, {text}")
            elif kind == "range" and t0 < hi and t1 > lo:
                out.append(f"At {_fmt(max(t0, origin) - origin)} to {_fmt(min(t1, hi) - origin)}, {text}")
        if has_speech and "<d>" not in "\n".join(out):
            out.append("Nobody speaks in this part.")
        if m1 in ("first_frame", "first_and_last") and k == 0:
            out.append("Keyframe anchor: <Picture 1> anchors the opening frame.")
        if m1 in ("last_frame", "first_and_last") and k == len(clips) - 1:
            pic = 2 if m1 == "first_and_last" else 1
            out.append(f"Keyframe anchor: <Picture {pic}> anchors the final frame.")
        n_shots = max(1, len(active))
        appears = "(appears in " + ", ".join(f"[Shot {j + 1}]" for j in range(n_shots)) + ")"
        local_head = re.sub(r"\(appears in [^)]*\)", appears, head)
        text = "\n".join(out)
        result.append(f"{local_head}\n{text}\n\n{tail}" if head else text)
    return result


def _add_direction(text: str, action: str, speech: str, speech_line: str) -> str:
    """Azione e battuta scritte dall'utente per una clip, dentro la descrizione."""
    head, body, tail = _split_sections(text)
    lines = [ln for ln in body.strip("\n").split("\n") if ln.strip()]
    if speech:
        lines = [ln for ln in lines if "<d>" not in ln and ln != "Nobody speaks in this part."]
        speech = speech.replace("<d>", "").replace("</d>", "").strip()
        lines.append(_DIALOGUE_RE.sub(lambda _m: f"<d>{speech}</d>", speech_line, count=1)
                     if speech_line else f"The character says: <d>{speech}</d>")
    if action:
        lines.insert(1 if lines else 0, action if action[-1] in ".!?" else f"{action}.")
    joined = "\n".join(lines)
    return f"{head}\n{joined}\n\n{tail}" if head else joined


def prompts_for_scene(
    prompt: str, clips: List[Dict[str, Any]], action: str = "", speech: str = "", silent: bool = False
) -> List[str]:
    """Prompt delle clip di una scena, o del tratto aggiunto in coda a un video gia' finito.

    Dal prompt del video restano soggetti, riferimenti, stile e ambiente; azione e battute sono solo quelle date
    qui, divise per frase fra le clip. Senza un'azione nuova la clip prosegue quella in corso.
    """
    head, body, tail = _split_sections(prompt)
    lines = [ln.strip() for ln in re.sub(r"\s*(?=\[Shot\s*\d+\]\s)", "\n", body).split("\n") if ln.strip()]
    speech_line = next((ln for ln in lines if "<d>" in ln and not _SHOT_RE.match(ln)), "")
    shots = [_AT_RE.sub("", _SHOT_RE.sub("", ln, count=1), count=1) for ln in lines if _SHOT_RE.match(ln)]
    kept = [ln for ln in lines if not _SHOT_RE.match(ln) and "<d>" not in ln and not _AT_RE.match(ln)
            and not _RANGE_RE.match(ln) and not ln.startswith("Keyframe anchor:")]
    shot = _DIALOGUE_RE.sub("", shots[-1]).strip() if shots else ""
    head = re.sub(r"\(appears in [^)]*\)", "(appears in [Shot 1])", head)
    weights = [float(c["new_frames"]) for c in clips]
    actions, lines_said = split_sentences(action, weights), split_sentences(speech, weights)
    out = []
    for k, clip in enumerate(clips):
        first = [f"[Shot 1] {shot}".strip()] if shots else kept[:1]
        others = kept if shots else kept[1:]
        if clip["transition"] == "continue":
            first = [f"{first[0]} {CONTINUE_NOTE}"] if first else [CONTINUE_NOTE]
        text = "\n".join(first + others)
        if head:
            text = f"{head}\n{text}\n\n{tail}"
        if actions[k] or lines_said[k]:
            text = _add_direction(text, actions[k], lines_said[k], speech_line)
        if silent and not lines_said[k]:
            text = _add_direction(text, "Nobody speaks in this part.", "", "")
        out.append(text)
    return out


def _clean(value: Any) -> str:
    return " ".join(str(value or "").split())


def _scene_prompts_for_job(prompt: str, scenes: List[Dict[str, Any]], clips: List[Dict[str, Any]], m1: str) -> List[str]:
    speeches = [_clean(s.get("speech")) for s in scenes]
    if not any(speeches):
        # dialogo scritto una volta sola nel prompt: si divide fra le scene in ordine
        said = " ".join(_clean(d) for d in _DIALOGUE_RE.findall(_split_sections(prompt)[1]))
        weights = [float(sum(c["new_frames"] for c in clips if c["scene"] == i)) for i in range(len(scenes))]
        speeches = split_sentences(said, weights)
    out: List[str] = []
    for i, scene in enumerate(scenes):
        own = [c for c in clips if c["scene"] == i]
        out += prompts_for_scene(prompt, own, _clean(scene.get("action")), speeches[i], silent=any(speeches))
    if m1 in ("first_frame", "first_and_last"):
        out[0] = _add_direction(out[0], "Keyframe anchor: <Picture 1> anchors the opening frame.", "", "")
    if m1 in ("last_frame", "first_and_last"):
        pic = 2 if m1 == "first_and_last" else 1
        out[-1] = _add_direction(out[-1], f"Keyframe anchor: <Picture {pic}> anchors the final frame.", "", "")
    return out


def prompts_for_job(prompt: str, overrides: Dict[str, Any], clips: List[Dict[str, Any]]) -> List[str]:
    """Prompt scritti per clip (dalla UI o via API) oppure divisione automatica del prompt unico."""
    if str(overrides.get("arch_mode") or "") == "char_swap":
        return [prompt] * len(clips)     # il movimento viene dal tratto di video sorgente
    mods = overrides.get("modifiers") if isinstance(overrides.get("modifiers"), dict) else {}
    scenes = scenes_of(overrides)
    if scenes:
        return _scene_prompts_for_job(prompt, scenes, clips, str(mods.get("m1") or "none"))
    auto = split_prompt(prompt, clips, str(mods.get("m1") or "none"))
    segments = (overrides.get("extended") or {}).get("segments")
    if not isinstance(segments, list) or not segments:
        return auto
    speech_line = next((ln.strip() for ln in prompt.split("\n") if "<d>" in ln), "")
    out = []
    for k, clip in enumerate(clips):
        # se la fascia VRAM e' cambiata il numero di clip puo' essere diverso: si tiene l'ordine nel tempo
        seg = segments[k if len(segments) == len(clips) else min(len(segments) - 1, k * len(segments) // len(clips))]
        text = str((seg or {}).get("prompt") or "").strip() if isinstance(seg, dict) else ""
        if not text:
            seg = seg if isinstance(seg, dict) else {}
            action = " ".join(str(seg.get("action") or "").split())
            speech = " ".join(str(seg.get("speech") or "").split())
            out.append(_add_direction(auto[k], action, speech, speech_line) if action or speech else auto[k])
            continue
        if clip["transition"] == "continue" and CONTINUE_NOTE not in text:
            head, body, tail = _split_sections(text)
            if head:
                body = body.strip("\n")
                first, sep, others = body.partition("\n")
                text = f"{head}\n{first} {CONTINUE_NOTE}{sep}{others}\n\n{tail}"
            else:
                text = f"{text}\n{CONTINUE_NOTE}"
        out.append(text)
    return out


# ------------------------------------------------------------ override per clip

def pick_method(overrides: Dict[str, Any], available: Optional[List[str]] = None) -> str:
    """Metodo di continuazione: ``mask`` (latenti bloccati) o ``guide`` (coda come keyframe).

    Con un video di riferimento M3 la maschera ha dato giunzioni rotte nelle misure pubblicate da LongTake,
    quindi in automatico si usa ``guide``.
    """
    wanted = str((overrides.get("extended") or {}).get("method") or "auto").lower()
    mods = overrides.get("modifiers") if isinstance(overrides.get("modifiers"), dict) else {}
    has_video_refs = any(isinstance(v, dict) and v.get("file") for v in ((mods.get("m3") or {}).get("video_refs") or []))
    is_cs = str(overrides.get("arch_mode") or "") == "char_swap"
    if is_cs:
        method = "mask"
    elif wanted in ("mask", "guide"):
        method = wanted
    else:
        method = "guide" if has_video_refs else "mask"
    if available is not None and method not in available:
        if is_cs or not available:
            raise LongVideoError(
                "Il motore installato non supporta la continuazione dei video lunghi: aggiorna ComfyUI (0.35 o successivo)."
            )
        method = available[0]
    return method


def resolve_chain_arch(overrides: Dict[str, Any], n_images: int, builder: Any = None) -> str:
    """Architettura unica per tutta la catena: "auto" non puo' cambiare modello da una clip all'altra."""
    arch = str(overrides.get("arch_mode") or "auto").strip().lower()
    if arch in ("fl2va", "ref2va", "char_swap"):
        return arch
    if n_images == 0:
        return "fl2va"
    if n_images <= 2 and builder is not None:
        cat = {e["id"]: e for e in builder._load_catalog().get("enhancer_loras", [])}
        nsfw = bool(getattr(builder.cfg, "enable_nsfw", False))
        for eid in overrides.get("enabled_enhancers") or []:
            spec = cat.get(str(eid))
            if (spec and spec.get("enabled", True) is not False and not (spec.get("nsfw") and not nsfw)
                    and spec.get("compatible_arch") == ["fl2va"]):
                return "fl2va"
    return "ref2va"


def is_ending(clips: List[Dict[str, Any]], k: int) -> bool:
    """La clip che arriva sull'ultimo fotogramma scelto; prolungando il video resta quella di prima."""
    return bool(clips[k].get("ending", k == len(clips) - 1))


def clip_inputs(
    overrides: Dict[str, Any], images: List[str], clips: List[Dict[str, Any]], k: int, arch: str, seed: int
) -> Tuple[List[str], Dict[str, Any]]:
    """Immagini e override della clip ``k`` da passare al builder normale."""
    clip = clips[k]
    ov = copy.deepcopy(overrides)
    ov.pop("extended", None)
    ov["seed"] = seed
    ov["arch_mode"] = arch
    first, last = k == 0, is_ending(clips, k)
    if arch == "char_swap":
        ov["duration_mode"] = "custom"
        ov["frames"] = clip["frames"]
        ov["video_frames_24fps"] = max(int(ov.get("video_frames_24fps") or 0) - clip["start_frame"], clip["frames"])
        pins = [p for p in str(ov.get("pins") or "").replace(",", " ").split() if p]
        if pins and all(p.isdigit() for p in pins):
            local = [int(p) - clip["start_frame"] for p in pins]
            # Viggle Remake vuole un pin per immagine o nessuno: valgono solo se cadono tutti in questa clip
            ov["pins"] = ", ".join(map(str, local)) if all(clip["overlap"] <= p < clip["frames"] for p in local) else ""
        return list(images), ov

    ov["duration_mode"] = "custom"
    ov["duration_sec"] = clip["frames"] / FPS
    ov["max_frames"] = clip["frames"]
    mods = ov["modifiers"] = dict(ov.get("modifiers") or {}) if isinstance(ov.get("modifiers"), dict) else {}
    m1 = str(mods.get("m1") or "none")
    if arch == "fl2va":
        mods["m1"] = "none"
        if len(images) == 1 and m1 == "last_frame":
            mods["m1"] = "last_frame" if last else "none"
            return (list(images) if last else []), ov
        if first and last:
            return list(images), ov
        if first:
            return list(images[:1]), ov
        if last and len(images) >= 2:
            mods["m1"] = "last_frame"
            return [images[1]], ov
        return [], ov
    if m1 == "first_and_last" and not (first and last):
        mods["m1"] = "first_frame" if first else ("last_frame" if last else "none")
    elif (m1 == "first_frame" and not first) or (m1 == "last_frame" and not last):
        mods["m1"] = "none"
    return list(images), ov


# ------------------------------------------------------------------------ grafi

def rel_dir(job_id: str) -> str:
    if not re.fullmatch(r"[A-Za-z0-9_-]{4,64}", job_id or ""):
        raise LongVideoError("ID job non valido")
    return f"{ROOT_DIR}/{job_id}"


def attach_chain(
    graph: Dict[str, Any], arch: str, clips: List[Dict[str, Any]], k: int, job_id: str, method: str, m1: str = "none",
    source_video_frames: Optional[int] = None,
) -> Dict[str, Any]:
    """Aggiunge al grafo di una clip la coda della precedente e il salvataggio dei latenti."""
    clip = clips[k]
    base = rel_dir(job_id)
    is_cs = arch == "char_swap"
    guider, sampler, save = ("116", "117", "121") if is_cs else ("126", "125", "149")
    if is_cs:
        # stesso punto del sorgente: VHS taglia video e audio a partire da questo frame (a 24 fps)
        graph["104"]["inputs"]["skip_first_frames"] = clip["start_frame"]
    else:
        if arch == "ref2va" and m1 == "first_and_last" and is_ending(clips, k) and k > 0:
            # l'ultimo fotogramma e' la seconda immagine, ma con m1=last_frame il builder ancora la prima
            for nid in ("970", "971"):
                if nid in graph and graph[nid]["inputs"].get("frame_idx") == -1:
                    graph[nid]["inputs"]["image"] = ["901", 0]
        for i in range(3):
            node = graph.get(f"95{i}")
            if node and node.get("class_type") == "VHS_LoadVideo" and source_video_frames:
                # il movimento di riferimento segue il tratto del video, finche' il file lo copre (minimo 2 s)
                frames = source_video_frames[i] if isinstance(source_video_frames, (list, tuple)) else source_video_frames
                if frames and frames - clip["start_frame"] >= 48:
                    node["inputs"]["skip_first_frames"] = clip["start_frame"]
    if clip["overlap"]:
        cond = graph[guider]["inputs"]["conditioning"]
        graph[NODE_CONTINUE] = {
            "class_type": "H3ChainContinue",
            "inputs": {
                "positive": cond,
                "latent": graph[sampler]["inputs"]["latent_image"],
                "previous": f"{base}/{clips[k - 1]['latent']}",
                "context_frames": clip["overlap"],
                "method": method,
                "carry_audio": not is_cs,
            },
        }
        graph[guider]["inputs"]["conditioning"] = [NODE_CONTINUE, 0]
        graph[sampler]["inputs"]["latent_image"] = [NODE_CONTINUE, 1]
    graph[NODE_SAVE_LATENT] = {
        "class_type": "H3ChainSaveLatent",
        "inputs": {"samples": [sampler, 0], "path": f"{base}/{clip['latent']}"},
    }
    graph[save]["inputs"]["filename_prefix"] = f"{base}/clips/tmp_{clip['index'] + 1:03d}"
    return graph


def build_assemble_graph(
    clips: List[Dict[str, Any]], job_id: str, video_vae: str, audio_vae: str, out_name: str, carry_audio: bool,
    crf: int = 16, crossfade_ms: float = 20.0,
) -> Dict[str, Any]:
    base = rel_dir(job_id)
    items = [
        {"path": f"{base}/{c['latent']}", "start_frame": c["start_frame"], "frames": c["frames"],
         "overlap": c["overlap"], "carry_audio": carry_audio}
        for c in clips
    ]
    return {
        NODE_VAE: {"class_type": "VAELoader", "inputs": {"vae_name": video_vae}},
        NODE_AUDIO_VAE: {"class_type": "VAELoader", "inputs": {"vae_name": audio_vae}},
        NODE_ASSEMBLE: {
            "class_type": "H3ChainAssemble",
            "inputs": {
                "vae": [NODE_VAE, 0], "audio_vae": [NODE_AUDIO_VAE, 0], "clips": json.dumps(items),
                "path": out_name, "crf": int(crf), "audio_crossfade_ms": float(crossfade_ms),
            },
        },
    }


# --------------------------------------------------------------------- manifest

class ChainStore:
    """Cartella e manifest di un video lungo."""

    def __init__(self, output_dir: Path, job_id: str):
        self.job_id = job_id
        self.output_dir = Path(output_dir)
        self.root = self.output_dir / rel_dir(job_id)
        self.manifest_path = self.root / "manifest.json"

    def load(self) -> Optional[Dict[str, Any]]:
        try:
            data = json.loads(self.manifest_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        return data if isinstance(data, dict) and data.get("version") == MANIFEST_VERSION else None

    def save(self, manifest: Dict[str, Any]) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        manifest["updated_at"] = time.time()
        tmp = self.manifest_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, self.manifest_path)

    @staticmethod
    def _clip_entry(clip: Dict[str, Any], prompt: str, seed: int) -> Dict[str, Any]:
        n = clip["index"] + 1
        return {
            **clip, "prompt": prompt, "seed": seed, "status": "pending", "seconds": None,
            "revision": 1, "latent": f"latents/clip_{n:03d}.safetensors", "video": f"clips/clip_{n:03d}.mp4",
        }

    def create(self, plan: Dict[str, Any], prompts: List[str], arch: str, method: str, seed: int) -> Dict[str, Any]:
        base_seed = seed if seed >= 0 else random.randint(1, 2**50)
        clips = []
        for clip, prompt in zip(plan["clips"], prompts):
            clips.append(self._clip_entry(clip, prompt, base_seed + clip["index"]))
        manifest = {
            "version": MANIFEST_VERSION, "job_id": self.job_id, "created_at": time.time(), "arch": arch,
            "method": method, "context_frames": plan["context_frames"], "total_frames": plan["total_frames"],
            "total_sec": plan["total_sec"], "clips": clips, "final": None,
        }
        self.save(manifest)
        return manifest

    def path(self, rel: str) -> Path:
        target = (self.root / rel).resolve()
        if self.root.resolve() not in target.parents:
            raise LongVideoError("Percorso non valido")
        return target

    def clip_ready(self, clip: Dict[str, Any]) -> bool:
        return clip.get("status") == "completed" and self.path(clip["latent"]).is_file()

    def archive(self, clip: Dict[str, Any]) -> None:
        """Sposta in old/ i file di una clip che sta per essere rigenerata."""
        for key in ("video", "latent"):
            src = self.path(clip[key])
            if src.is_file():
                dst = self.root / "old" / f"{src.stem}_v{clip.get('revision', 1)}{src.suffix}"
                dst.parent.mkdir(parents=True, exist_ok=True)
                os.replace(src, dst)

    def invalidate_from(self, manifest: Dict[str, Any], index: int, prompt: Optional[str] = None,
                        seed: Optional[int] = None) -> List[int]:
        """Rigenera la clip ``index`` e quelle che dipendono dalla sua coda, fino al prossimo stacco."""
        clips = manifest["clips"]
        if not 0 <= index < len(clips):
            raise LongVideoError("Clip inesistente")
        touched = []
        for clip in clips[index:]:
            if touched and clip["transition"] == "cut":
                break
            touched.append(clip["index"])
            if clip.get("status") == "pending":
                continue
            self.archive(clip)
            clip["revision"] = int(clip.get("revision", 1)) + 1
            clip["seed"] = int(clip["seed"]) + 100003
            clip["status"], clip["seconds"] = "pending", None
        if prompt:
            clips[index]["prompt"] = prompt
        if seed is not None and seed >= 0:
            clips[index]["seed"] = int(seed)
        manifest["final"] = None
        self.save(manifest)
        return touched

    def extend(self, manifest: Dict[str, Any], new_clips: List[Dict[str, Any]], prompts: List[str]) -> None:
        """Accoda clip a un video gia' generato: le precedenti non si rifanno, si riunisce solo il finale."""
        clips = manifest["clips"]
        for k, clip in enumerate(clips):
            clip["ending"] = is_ending(clips, k)
        seed = max(int(c["seed"]) for c in clips) + 1
        for i, (clip, prompt) in enumerate(zip(new_clips, prompts)):
            clips.append({**self._clip_entry(clip, prompt, seed + i), "ending": False})
        end = clips[-1]["start_frame"] + clips[-1]["frames"]
        manifest.update(total_frames=end, total_sec=round(end / FPS, 3), final=None)
        self.save(manifest)

    def delete_parts(self) -> int:
        """Elimina clip parziali e latenti (il video finale sta fuori da questa cartella). Byte liberati."""
        freed = sum(p.stat().st_size for p in self.root.rglob("*") if p.is_file()) if self.root.is_dir() else 0
        shutil.rmtree(self.root, ignore_errors=True)
        return freed


def summary(manifest: Dict[str, Any], job_id: str, store: Optional[ChainStore] = None) -> Dict[str, Any]:
    """Vista per API e UI."""
    clips = []
    for c in manifest["clips"]:
        ready = c.get("status") == "completed" and (store is None or store.path(c["video"]).is_file())
        clips.append({
            "index": c["index"], "status": c["status"], "transition": c["transition"], "frames": c["frames"],
            "start_sec": c["start_sec"], "end_sec": c["end_sec"], "seconds": c.get("seconds"), "seed": c["seed"],
            "revision": c.get("revision", 1), "prompt": c.get("prompt", ""),
            "url": f"/api/v1/jobs/{job_id}/clips/{c['index'] + 1}?v={c.get('revision', 1)}" if ready else None,
        })
    done = [c for c in clips if c["status"] == "completed"]
    return {
        "clips": clips, "count": len(clips), "done": len(done), "total_sec": manifest["total_sec"],
        "total_frames": manifest["total_frames"], "method": manifest["method"], "context_frames": manifest["context_frames"],
        "final": manifest.get("final"),
    }


def eta_seconds(manifest: Dict[str, Any], current: Optional[int], elapsed: float) -> Optional[float]:
    """Tempo rimanente stimato dalle clip gia' fatte, in proporzione ai frame. ``None`` finche' non c'e' una misura."""
    done = [(c["seconds"], c["frames"]) for c in manifest["clips"] if c.get("seconds") and c["status"] == "completed"]
    if not done:
        return None
    rate = sum(s for s, _ in done) / sum(f for _, f in done)
    left = sum(c["frames"] * rate for c in manifest["clips"] if c["status"] != "completed")
    if current is not None:
        left -= min(elapsed, manifest["clips"][current]["frames"] * rate * 0.95)
    return round(max(0.0, left), 1)


def disk_needed_bytes(plan: Dict[str, Any], megapixels: float) -> int:
    """Spazio per latenti, clip e video finale (stima prudente: 3 MB al secondo a 0,4 MP per ogni copia)."""
    mp = max(0.2, float(megapixels or 0.4))
    sec = plan["sampled_frames"] / FPS
    latent = plan["sampled_frames"] / 17 * 5 * 24 * (mp * 1_048_576 / 256) * 4
    return int(latent + sec * 2 * 3_000_000 * mp / 0.4)


# -------------------------------------------------------------- Pass 2 a pezzi

PP_CHUNK_FRAMES = 240
PP_CHUNK_THRESHOLD = 400


def postprocess_chunks(total_frames: int, chunk: int = PP_CHUNK_FRAMES) -> List[Dict[str, int]]:
    """Pezzi pari, con un fotogramma in piu' in coda per interpolare anche fra un pezzo e l'altro."""
    chunk -= chunk % 2
    starts = list(range(0, total_frames, chunk))
    if len(starts) > 1 and total_frames - starts[-1] < 8:
        starts.pop()
    out = []
    for i, s in enumerate(starts):
        last = i == len(starts) - 1
        size = total_frames - s if last else chunk
        out.append({"skip": s, "frames": size, "load": size if last else size + 1, "last": int(last)})
    return out


def limit_postprocess_graph(graph: Dict[str, Any], part: Dict[str, int], rife_mode: str, prefix: str) -> Dict[str, Any]:
    """Applica un pezzo al grafo di Pass 2 gia' costruito; l'audio si aggiunge solo alla fine."""
    graph["200"]["inputs"]["skip_first_frames"] = part["skip"]
    graph["200"]["inputs"]["frame_load_cap"] = part["load"]
    graph["204"]["inputs"].pop("audio", None)
    graph["204"]["inputs"]["filename_prefix"] = prefix
    if not part["last"]:
        ratio = {"2x_48fps": 2.0, "60fps": 2.5}.get(rife_mode, 1.0)
        graph["206"] = {
            "class_type": "H3ChainTrim",
            "inputs": {"images": graph["204"]["inputs"]["images"], "count": int(part["frames"] * ratio)},
        }
        graph["204"]["inputs"]["images"] = ["206", 0]
    return graph


def build_concat_graph(pieces: List[str], audio_from: Path, output_dir: Path, out_name: str) -> Dict[str, Any]:
    return {
        NODE_CONCAT: {
            "class_type": "H3ChainConcat",
            "inputs": {
                "parts": json.dumps(pieces),
                "audio_from": Path(audio_from).resolve().relative_to(Path(output_dir).resolve()).as_posix(),
                "path": out_name,
            },
        },
    }
