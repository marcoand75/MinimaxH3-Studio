"""Character Swap con il modello GGUF: fa stare il calcolo nella VRAM.

In Viggle Remake il video sorgente e le foto raddoppiano i token, e H3-Optimizations non divide a blocchi il
calcolo dei modelli GGUF. A 736 px il solo strato MLP chiederebbe piu' di 7 GB: qui lavora ``MLP_ROWS`` token
alla volta. Ogni token e' indipendente dagli altri, quindi il risultato non cambia.

Inoltre ComfyUI decide quanti pesi caricare senza contare sorgente e foto, e i modelli GGUF non usano
DynamicVRAM, che libera i pesi quando serve.

Se pesi e calcolo non ci stanno insieme, i pesi restano in RAM e passano dalla scheda un blocco alla volta.
Con schede abbastanza grandi il caricamento resta quello normale.
"""

import logging
import math

import torch

import comfy.model_management as mm
import comfy.patcher_extension

_LOGGER = logging.getLogger("h3_swap_memory")

VALUES_PER_TOKEN = 24 * 2 * 2  # canali latenti per la patch 2x2 di MiniMax H3
# q|k|v fusi (3 x 7168), uscita dell'attenzione (7168), ingresso normalizzato e residuo (2 x 5376), a 16 bit
BYTES_PER_TOKEN = (4 * 7168 + 2 * 5376) * 2
MLP_ROWS = 16384
MARGIN = 1536 * 1024 * 1024  # altri programmi, un blocco di pesi, frammentazione


def count_tokens(noise_shape, conds):
    """Token del video da generare piu' quelli di sorgente, foto e fotogrammi ancorati."""
    extra = 0
    for group in conds.values():
        size = 0
        for cond in group:
            blocks = list(cond.get("minimax_refs") or []) + list(cond.get("minimax_keyframes") or [])
            size = max(size, sum(b["latent"].numel() for b in blocks if b.get("latent") is not None))
        extra = max(extra, size)
    return (math.prod(noise_shape[1:]) + extra) // VALUES_PER_TOKEN


def must_offload(tokens, model_bytes, total_bytes):
    return tokens * BYTES_PER_TOKEN + model_bytes + MARGIN > total_bytes


def chunked_mlp(mlp, rows=MLP_ROWS):
    run = mlp.forward

    def forward(x):
        if x.shape[0] <= rows:
            return run(x)
        out = torch.empty_like(x)
        for a in range(0, x.shape[0], rows):
            out[a:a + rows] = run(x[a:a + rows])
        return out

    return forward


def _prepare(executor, model, noise_shape, conds, *args, **kwargs):
    if not model.is_dynamic():
        tokens = count_tokens(noise_shape, conds)
        if must_offload(tokens, model.model_size(), mm.get_total_memory(model.load_device)):
            _LOGGER.info("Character Swap: %d token, pesi in RAM per lasciare spazio al calcolo", tokens)
            kwargs["force_offload"] = True
    return executor(model, noise_shape, conds, *args, **kwargs)


class H3SwapMemory:
    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {"model": ("MODEL",)}}

    RETURN_TYPES = ("MODEL",)
    FUNCTION = "patch"
    CATEGORY = "MiniMax H3 Studio"

    def patch(self, model):
        model = model.clone()
        for i, block in enumerate(model.get_model_object("diffusion_model.blocks")):
            model.add_object_patch(f"diffusion_model.blocks.{i}.mlp.forward", chunked_mlp(block.mlp))
        model.add_wrapper_with_key(comfy.patcher_extension.WrappersMP.PREPARE_SAMPLING, "h3_swap_memory", _prepare)
        return (model,)


NODE_CLASS_MAPPINGS = {"H3SwapMemory": H3SwapMemory}
NODE_DISPLAY_NAME_MAPPINGS = {"H3SwapMemory": "H3 Studio · Memoria Character Swap"}
