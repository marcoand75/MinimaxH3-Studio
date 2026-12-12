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
}

# Nodi dinamici iniettati dal builder (riferimenti immagine)
_DYNAMIC_PREFIXES = ("90", "91")  # 90x = LoadImage, 91x = ResizeImageMaskNode


def label_for(node_id: str, lang: str = "it") -> Dict[str, str]:
    """Etichetta e fase per un node_id (supporta i nodi dinamici 90x/91x, 148 e 200+)."""
    if node_id == "148":
        return {"stage": "sampling", "label": "Anteprima live (TAESD)" if lang != "en" else "Live preview (TAESD)"}
    entry = NODE_LABELS.get(node_id)
    if entry:
        return {"stage": entry["stage"], "label": entry.get(lang) or entry["it"]}
    if node_id.isdigit() and int(node_id) >= 200:
        n = int(node_id) - 199
        return {"stage": "loaders", "label": f"Enhancer LoRA #{n}"}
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
    return {"stage": "conditioning", "label": f"Nodo {node_id}"}


def stage_info(stage_id: str, lang: str = "it") -> str:
    for s in STAGES:
        if s["id"] == stage_id:
            return s.get(lang) or s["it"]
    return stage_id


def stages() -> List[Dict[str, str]]:
    return STAGES