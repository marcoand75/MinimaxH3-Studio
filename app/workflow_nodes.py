"""Mappa dei nodi del workflow H3 (per diagramma e avanzamento in UI).

Associa a ogni node_id del grafo API un'etichetta (IT/EN) e una fase, così la
UI può mostrare uno *schema parlante* del lavoro in esecuzione: quale nodo è
attivo, quali sono completati, e in che fase del workflow ci si trova.

Le fasi sono raggruppate in ordine di esecuzione tipico:
    loaders -> conditioning -> sampling -> decode -> output
"""

from typing import Dict, List

STAGES: List[Dict[str, str]] = [
    {"id": "loaders", "it": "Caricamento modelli", "en": "Model loading"},
    {"id": "conditioning", "it": "Conditioning riferimento", "en": "Reference conditioning"},
    {"id": "sampling", "it": "Campionamento", "en": "Sampling"},
    {"id": "decode", "it": "Decodifica video/audio", "en": "Video/audio decode"},
    {"id": "output", "it": "Salvataggio", "en": "Output"},
]

# node_id -> (fase, etichetta IT, etichetta EN)
NODE_LABELS: Dict[str, Dict[str, str]] = {
    "115": {"stage": "conditioning", "it": "Risoluzione (aspetto/megapixel)", "en": "Resolution (aspect/megapixels)"},
    "119": {"stage": "loaders", "it": "Caricamento Video VAE", "en": "Loading Video VAE"},
    "120": {"stage": "loaders", "it": "Caricamento Audio VAE", "en": "Loading Audio VAE"},
    "121": {"stage": "decode", "it": "Decodifica audio", "en": "Audio decode"},
    "122": {"stage": "decode", "it": "Decodifica video", "en": "Video decode"},
    "123": {"stage": "sampling", "it": "Selezione sampler", "en": "Sampler select"},
    "124": {"stage": "sampling", "it": "Scheduler", "en": "Scheduler"},
    "125": {"stage": "sampling", "it": "Sampling custom avanzato", "en": "Advanced custom sampling"},
    "126": {"stage": "sampling", "it": "Guida condizionamento", "en": "Conditioning guide"},
    "127": {"stage": "loaders", "it": "Caricamento modello UNet (DiT)", "en": "Loading UNet model (DiT)"},
    "128": {"stage": "loaders", "it": "Caricamento text encoder (CPU)", "en": "Loading text encoder (CPU)"},
    "129": {"stage": "sampling", "it": "Generazione rumore", "en": "Noise generation"},
    "130": {"stage": "output", "it": "Assemblaggio video + audio", "en": "Video + audio assembly"},
    "131": {"stage": "conditioning", "it": "Calcolo lunghezza frame", "en": "Frame length computation"},
    "132": {"stage": "conditioning", "it": "Durata (secondi)", "en": "Duration (seconds)"},
    "136": {"stage": "conditioning", "it": "Conditioning MiniMax H3 (riferimenti)", "en": "MiniMax H3 conditioning (references)"},
    "138": {"stage": "conditioning", "it": "Prompt", "en": "Prompt"},
    "141": {"stage": "loaders", "it": "Switch Turbo LoRA", "en": "Turbo LoRA switch"},
    "142": {"stage": "sampling", "it": "Switch numero step", "en": "Steps switch"},
    "143": {"stage": "sampling", "it": "Step Full Quality", "en": "Full-quality steps"},
    "144": {"stage": "sampling", "it": "Step Turbo", "en": "Turbo steps"},
    "145": {"stage": "loaders", "it": "Applicazione Turbo LoRA", "en": "Applying Turbo LoRA"},
    "146": {"stage": "conditioning", "it": "Flag Turbo LoRA", "en": "Turbo LoRA flag"},
    "149": {"stage": "output", "it": "Salvataggio MP4", "en": "Saving MP4"},
    "152": {"stage": "sampling", "it": "Ottimizzazione memoria H3", "en": "H3 memory optimization"},
    "153": {"stage": "sampling", "it": "Limite residenza VBAR", "en": "VBAR residency limiter"},
    "154": {"stage": "sampling", "it": "Attenzione sparsa H3", "en": "H3 sparse attention"},
    "155": {"stage": "loaders", "it": "Preparazione AnyFlow 2.0", "en": "AnyFlow 2.0 setup"},
}

CHAR_SWAP_NODE_LABELS: Dict[str, Dict[str, str]] = {
    "100": {"stage": "loaders", "it": "Caricamento UNet Character Swap", "en": "Loading Character Swap UNet"},
    "101": {"stage": "loaders", "it": "Caricamento text encoder (CPU)", "en": "Loading text encoder (CPU)"},
    "102": {"stage": "loaders", "it": "Caricamento Video VAE", "en": "Loading Video VAE"},
    "103": {"stage": "loaders", "it": "Caricamento Audio VAE", "en": "Loading Audio VAE"},
    "104": {"stage": "conditioning", "it": "Caricamento video sorgente", "en": "Loading source video"},
    "105": {"stage": "conditioning", "it": "Caricamento Persona (ref_1)", "en": "Loading Person (ref_1)"},
    "106": {"stage": "conditioning", "it": "Caricamento Accessori (ref_2)", "en": "Loading Outfit/Props (ref_2)"},
    "107": {"stage": "conditioning", "it": "Caricamento Ambiente (ref_3)", "en": "Loading Scene (ref_3)"},
    "110": {"stage": "conditioning", "it": "Conditioning Viggle Remake", "en": "Viggle Remake conditioning"},
    "111": {"stage": "sampling", "it": "Ottimizzazione memoria H3", "en": "H3 memory optimization"},
    "112": {"stage": "sampling", "it": "Remake Keyframe Until", "en": "Remake Keyframe Until"},
    "113": {"stage": "sampling", "it": "Generazione rumore Remake", "en": "Remake noise generation"},
    "114": {"stage": "sampling", "it": "Selezione sampler (euler)", "en": "Sampler select (euler)"},
    "115": {"stage": "sampling", "it": "Manual Sigmas (6 step)", "en": "Manual Sigmas (6 steps)"},
    "116": {"stage": "sampling", "it": "Guida condizionamento", "en": "Conditioning guide"},
    "117": {"stage": "sampling", "it": "Sampling Character Swap", "en": "Character Swap sampling"},
    "118": {"stage": "decode", "it": "Decodifica video", "en": "Video decode"},
    "119": {"stage": "decode", "it": "Decodifica audio", "en": "Audio decode"},
    "120": {"stage": "output", "it": "Assemblaggio video + audio", "en": "Video + audio assembly"},
    "121": {"stage": "output", "it": "Salvataggio MP4", "en": "Saving MP4"},
    "122": {"stage": "sampling", "it": "Memoria Character Swap", "en": "Character Swap memory"},
}

# Nodi dei video lunghi (app/long_video.py), uguali per tutte le architetture
CHAIN_NODE_LABELS: Dict[str, Dict[str, str]] = {
    "180": {"stage": "conditioning", "it": "Aggancio alla clip precedente (latenti)", "en": "Linking to the previous clip (latents)"},
    "181": {"stage": "output", "it": "Salvataggio latenti della clip", "en": "Saving clip latents"},
    "185": {"stage": "loaders", "it": "Caricamento Video VAE", "en": "Loading Video VAE"},
    "186": {"stage": "loaders", "it": "Caricamento Audio VAE", "en": "Loading Audio VAE"},
    "187": {"stage": "decode", "it": "Unione delle clip dai latenti", "en": "Joining clips from latents"},
    "188": {"stage": "output", "it": "Unione dei pezzi del Pass 2", "en": "Joining Pass 2 parts"},
}

# Nodi dinamici iniettati dal builder (riferimenti immagine)
_DYNAMIC_PREFIXES = ("90", "91")  # 90x = LoadImage, 91x = ResizeImageMaskNode


def label_for(node_id: str, lang: str = "it", arch: str = "ref2va") -> Dict[str, str]:
    """Etichetta e fase per un node_id (supporta ref2va, char_swap, 90x/91x, 148 e 200+)."""
    if arch == "char_swap":
        cs_entry = CHAR_SWAP_NODE_LABELS.get(node_id)
        if cs_entry:
            return {"stage": cs_entry["stage"], "label": cs_entry.get(lang) or cs_entry["it"]}
    chain = CHAIN_NODE_LABELS.get(node_id)
    if chain:
        return {"stage": chain["stage"], "label": chain.get(lang) or chain["it"]}
    if node_id == "148":
        return {"stage": "sampling", "label": "Anteprima live (TAESD)" if lang != "en" else "Live preview (TAESD)"}
    entry = NODE_LABELS.get(node_id)
    if entry:
        return {"stage": entry["stage"], "label": entry.get(lang) or entry["it"]}
    if node_id.isdigit() and 200 <= int(node_id) < 900:
        n = int(node_id) - 199
        return {"stage": "loaders", "label": f"Enhancer LoRA #{n}"}
    extra = {
        "95": ("Caricamento video di riferimento (M3) #{i}", "Loading reference video (M3) #{i}"),
        "96": ("Caricamento audio di riferimento (M3) #{i}", "Loading reference audio (M3) #{i}"),
        "97": ("Ancoraggio keyframe (M1) #{i}", "Keyframe anchor (M1) #{i}"),
    }
    if len(node_id) == 3 and node_id[:2] in extra:
        it_lbl, en_lbl = extra[node_id[:2]]
        return {"stage": "conditioning", "label": (en_lbl if lang == "en" else it_lbl).format(i=node_id[2])}
    for prefix, kind in (("90", "load"), ("91", "resize")):
        if node_id.startswith(prefix) and node_id != prefix:
            idx = node_id[len(prefix):] or "?"
            if kind == "load":
                return {
                    "stage": "conditioning",
                    "label": (f"Caricamento immagine riferimento #{idx}" if lang != "en"
                              else f"Loading reference image #{idx}"),
                }
            return {
                "stage": "conditioning",
                "label": (f"Ridimensionamento riferimento #{idx}" if lang != "en"
                          else f"Resizing reference #{idx}"),
            }
    return {"stage": "conditioning", "label": (f"Node {node_id}" if lang == "en" else f"Nodo {node_id}")}


def stage_info(stage_id: str, lang: str = "it") -> str:
    for s in STAGES:
        if s["id"] == stage_id:
            return s.get(lang) or s["it"]
    return stage_id


def stages() -> List[Dict[str, str]]:
    return STAGES