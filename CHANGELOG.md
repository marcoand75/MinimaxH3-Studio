# Changelog

Tutte le modifiche rilevanti a questo progetto sono documentate in questo file.
Il formato è basato su [Keep a Changelog](https://keepachangelog.com/it/1.1.0/) e il progetto
aderisce al [Semantic Versioning](https://semver.org/lang/it/).

## [Unreleased]

### Aggiunto — 2026-12-05

- Step 0: analisi del piano (`PLAN.md`, 2666 righe) e verifica delle verità tecniche contro
  l'installazione ComfyUI reale (`M:\ComfyUI_windows_portable\ComfyUI`):
  - confermato `MiniMaxH3ReferenceToVideo` come nodo **nativo del core** (`comfy_extras/nodes_minimax_h3.py`),
    con autogrow `ref_image_0..9`, `ref_image_size` (`match`/`max`) e presentazione `<Picture i>: `;
  - confermati i flag CLI reali (`--disable-auto-launch`, `--disable-metadata`, `--listen`, `--port`,
    `--output-directory`, `--input-directory`, `--cuda-device`);
  - verificati gli schema di `H3MemoryOptimization` / `H3AIMDOResidencyLimiter` / `H3SparseAttention`
    (`custom_nodes/H3-Optimizations`) e di `UnetLoaderGGUF` / `CLIPLoaderGGUF` (`ComfyUI-GGUF`, type `minimax`);
  - verificati i widget/input di `ResolutionSelector`, `ComfyMathExpression`, `CreateVideo`, `SaveVideo`
    usati nel template API.
- Step 1: scaffolding progetto e documentazione — `.gitignore`, `AGENTS.md`, `CHANGELOG.md`,
  `docs/DECISIONS.md`, `docs/ARCHITECTURE.md`, `docs/API.md`, `docs/MODELS.md`, `docs/DEPLOYMENT.md`,
  struttura directory (`engine/ComfyUI/models_registry/{diffusion_models,text_encoders,vae,loras,embeddings}`,
  `data/inputs`, `outputs`, `temp_downloads`, `runtime`).