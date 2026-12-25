"""Fa convivere AnyFlow 2.0 con H3-Optimizations.

AnyFlow 2.0 sostituisce ``FinalLayer.forward`` sulla classe; ``H3MemoryOptimization`` ne installa una sua
sull'istanza, che ha la precedenza: le teste a 128 basi verrebbero ignorate senza errori e il video uscirebbe
sbagliato. Questo nodo, messo prima di H3-Optimizations, registra sull'istanza un ``forward`` che passa da quello
di AnyFlow. H3-Optimizations riconosce le patch di altri e le lascia al loro posto.

Il calcolo resta a blocchi di ``chunk_rows`` righe, come in H3-Optimizations, per non aumentare la VRAM.
"""

import torch

FINAL_LAYER_KEY = "diffusion_model.final_layer.forward"


def _slices(seg, step):
    """Divide (inizio, fine, riga) in blocchi; ``riga`` puo' essere un indice per ogni token (latenti con maschera)."""
    first, last, row = seg
    per_token = torch.is_tensor(row) and row.ndim > 0
    for a in range(first, max(last, first + 1), step):
        b = min(a + step, last)
        yield a, b, (row[a - first:b - first] if per_token else row)


def _empty(seg):
    first, _, row = seg
    return first, first, (row[:0] if torch.is_tensor(row) and row.ndim > 0 else row)


def chunked_forward(layer, chunk_rows):
    def forward(x, t_emb, video_seg, audio_seg, sigma, sample_sigmas, grids):
        run = type(layer).forward  # letto a ogni passo: e' quello installato da AnyFlow
        video = [run(layer, x, t_emb, s, _empty(audio_seg), sigma, sample_sigmas, grids)[0]
                 for s in _slices(video_seg, chunk_rows)]
        audio = run(layer, x, t_emb, _empty(video_seg), audio_seg, sigma, sample_sigmas, grids)[1]
        return [video[0] if len(video) == 1 else torch.cat(video), audio]

    return forward


class H3AnyFlowBridge:
    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {
            "model": ("MODEL",),
            "chunk_rows": ("INT", {"default": 4096, "min": 256, "max": 65536, "step": 256}),
        }}

    RETURN_TYPES = ("MODEL",)
    FUNCTION = "patch"
    CATEGORY = "MiniMax H3 Studio"

    def patch(self, model, chunk_rows):
        if "anyflow2_head" not in model.model_options.get("transformer_options", {}):
            raise ValueError("H3AnyFlowBridge va collegato dopo il nodo AnyFlow 2.0 LoRA")
        model = model.clone()
        layer = model.get_model_object("diffusion_model.final_layer")
        model.add_object_patch(FINAL_LAYER_KEY, chunked_forward(layer, int(chunk_rows)))
        return (model,)


NODE_CLASS_MAPPINGS = {"H3AnyFlowBridge": H3AnyFlowBridge}
NODE_DISPLAY_NAME_MAPPINGS = {"H3AnyFlowBridge": "H3 AnyFlow Bridge"}
