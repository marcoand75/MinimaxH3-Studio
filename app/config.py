"""Configurazione applicativa: modelli Pydantic v2 e persistenza atomica di config.json.

Tutte le scritture passano da file temporaneo + fsync + os.replace per evitare
corruzioni del file di configurazione su interruzione repentina (ADR qualità).
"""

import json
import os
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field

BASE_DIR = Path(__file__).resolve().parent.parent
CONFIG_FILE = BASE_DIR / "config.json"

# Repository di riferimento per i custom node (fallback git, vedi ADR-003)
COMFYUI_REPO = "https://github.com/Comfy-Org/ComfyUI.git"
H3_OPTIMIZATIONS_REPO = "https://github.com/Zironic/H3-Optimizations.git"
COMFYUI_GGUF_REPO = "https://github.com/city96/ComfyUI-GGUF.git"
H3_MODALITY_LORA_LOADER_REPO = "https://github.com/Dantemss/ComfyUI-H3-Modality-Lora-Loader.git"

DEFAULT_MODEL_SOURCE = "https://huggingface.co/Comfy-Org/MiniMax-H3/resolve/main"


class ModelAssetSpec(BaseModel):
    """Singolo file modello (.safetensors / .gguf) con percorso assoluto per-slot."""

    path: str
    source_url: str = ""
    sha256: str = ""
    format: Literal["safetensors", "gguf", "auto"] = "auto"

    def detected_format(self) -> str:
        if self.format != "auto":
            return self.format
        return "gguf" if self.path.lower().endswith(".gguf") else "safetensors"


class PathsConfig(BaseModel):
    install_dir: str = str(BASE_DIR)
    default_models_dir: str = str(BASE_DIR / "models")
    temp_download_dir: str = str(BASE_DIR / "temp_downloads")
    output_dir: str = str(BASE_DIR / "outputs")
    input_staging_dir: str = str(BASE_DIR / "data" / "inputs")


class ModelAssetsConfig(BaseModel):
    """I 5 slot obbligatori del workflow ref2va (UNet, CLIP, VAE video/audio, LoRA)."""

    unet_model: ModelAssetSpec = Field(
        default_factory=lambda: ModelAssetSpec(
            path=str(BASE_DIR / "models" / "diffusion_models" / "minimax_h3_ref2va_pruned_int8_convrot.safetensors"),
            source_url=f"{DEFAULT_MODEL_SOURCE}/diffusion_models/minimax_h3_ref2va_pruned_int8_convrot.safetensors",
        )
    )
    # Profilo "fast": checkpoint w6a8 (14,9 GB) per GPU con poca VRAM (8 GB)
    unet_model_fast: ModelAssetSpec = Field(
        default_factory=lambda: ModelAssetSpec(
            path=str(BASE_DIR / "models" / "diffusion_models" / "minimax_h3_ref2va_pruned_w6a8.safetensors"),
            source_url=f"{DEFAULT_MODEL_SOURCE}/diffusion_models/minimax_h3_ref2va_pruned_w6a8.safetensors",
        )
    )
    # Profilo "ultra": checkpoint NF4 (16,0 GB) per 6 GB VRAM con offload
    unet_model_ultra: ModelAssetSpec = Field(
        default_factory=lambda: ModelAssetSpec(
            path=str(BASE_DIR / "models" / "diffusion_models" / "minimax-h3-ref2va-nf4.safetensors"),
            source_url="https://huggingface.co/Kijai/MiniMax-H3-experimental/resolve/main/minimax-h3-ref2va-nf4.safetensors",
        )
    )
    # Profili GGUF per fascia VRAM (unsloth/MiniMax-H3-GGUF)
    unet_model_6gb: ModelAssetSpec = Field(
        default_factory=lambda: ModelAssetSpec(
            path=str(BASE_DIR / "models" / "diffusion_models" / "MINIMAX-H3" / "minimax_h3_ref2va_pruned-Q2_K.gguf"),
            source_url="https://huggingface.co/unsloth/MiniMax-H3-GGUF/resolve/main/minimax_h3_ref2va_pruned-Q2_K.gguf",
        )
    )
    unet_model_8gb: ModelAssetSpec = Field(
        default_factory=lambda: ModelAssetSpec(
            path=str(BASE_DIR / "models" / "diffusion_models" / "MINIMAX-H3" / "minimax_h3_ref2va_pruned-Q3_K.gguf"),
            source_url="https://huggingface.co/unsloth/MiniMax-H3-GGUF/resolve/main/minimax_h3_ref2va_pruned-Q3_K.gguf",
        )
    )
    unet_model_10gb: ModelAssetSpec = Field(
        default_factory=lambda: ModelAssetSpec(
            path=str(BASE_DIR / "models" / "diffusion_models" / "MINIMAX-H3" / "minimax_h3_ref2va_pruned-Q4_K.gguf"),
            source_url="https://huggingface.co/unsloth/MiniMax-H3-GGUF/resolve/main/minimax_h3_ref2va_pruned-Q4_K.gguf",
        )
    )
    text_encoder: ModelAssetSpec = Field(
        default_factory=lambda: ModelAssetSpec(
            path=str(BASE_DIR / "models" / "text_encoders" / "qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors"),
            source_url=f"{DEFAULT_MODEL_SOURCE}/text_encoders/qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors",
        )
    )
    text_encoder_int4: ModelAssetSpec = Field(
        default_factory=lambda: ModelAssetSpec(
            path=str(BASE_DIR / "models" / "text_encoders" / "minimaxH3INT4Convrot_qwen3vl32bInt4.safetensors"),
            source_url="",
        )
    )
    video_vae: ModelAssetSpec = Field(
        default_factory=lambda: ModelAssetSpec(
            path=str(BASE_DIR / "models" / "vae" / "minimax_h3_video_vae_fp16.safetensors"),
            source_url=f"{DEFAULT_MODEL_SOURCE}/vae/minimax_h3_video_vae_fp16.safetensors",
        )
    )
    audio_vae: ModelAssetSpec = Field(
        default_factory=lambda: ModelAssetSpec(
            path=str(BASE_DIR / "models" / "vae" / "minimax_h3_audio_vae_fp32.safetensors"),
            source_url=f"{DEFAULT_MODEL_SOURCE}/vae/minimax_h3_audio_vae_fp32.safetensors",
        )
    )
    turbo_lora: ModelAssetSpec = Field(
        default_factory=lambda: ModelAssetSpec(
            path=str(BASE_DIR / "models" / "loras" / "minimax_h3_ref2v_turbo_8step_v1.0_768p_comfyui_bf16.safetensors"),
            source_url=f"{DEFAULT_MODEL_SOURCE}/loras/minimax_h3_ref2v_turbo_8step_v1.0_768p_comfyui_bf16.safetensors",
        )
    )
    char_swap_unet: ModelAssetSpec = Field(
        default_factory=lambda: ModelAssetSpec(
            path=str(BASE_DIR / "models" / "diffusion_models" / "viggle_remake_swap-Q4_K_M.gguf"),
            source_url="https://huggingface.co/Viggle/Viggle-Remake/resolve/main/gguf/viggle_remake_swap-Q4_K_M.gguf",
            format="gguf",
        )
    )
    char_swap_unet_int8: ModelAssetSpec = Field(
        default_factory=lambda: ModelAssetSpec(
            path=str(BASE_DIR / "models" / "diffusion_models" / "viggle_remake_swap_pruned_int8_convrot.safetensors"),
            source_url="https://huggingface.co/Viggle/Viggle-Remake/resolve/main/int8/viggle_remake_swap_pruned_int8_convrot.safetensors",
            format="safetensors",
        )
    )
    upscale_fast_2x: ModelAssetSpec = Field(
        default_factory=lambda: ModelAssetSpec(
            path=str(BASE_DIR / "models" / "upscale_models" / "RealESRGAN_x2plus.pth"),
            source_url="https://github.com/xinntao/Real-ESRGAN/releases/download/v0.2.1/RealESRGAN_x2plus.pth",
        )
    )
    extra_models_catalog: List[Dict[str, str]] = Field(default_factory=list)


class NetworkConfig(BaseModel):
    host: str = "0.0.0.0"
    port: int = 8000
    api_key: str = ""
    comfy_internal_host: str = "127.0.0.1"
    comfy_internal_port: int = 8188


class EngineConfig(BaseModel):
    auto_start_on_boot: bool = True
    idle_unload_timeout_sec: int = 0
    cuda_device_id: int = 0
    # cuda = NVIDIA (predefinito); xpu = Intel Arc serie B, sperimentale.
    # Si cambia con "python -m app.bootstrap_engine --gpu ...", non a mano.
    gpu_backend: Literal["cuda", "xpu"] = "cuda"
    extra_cli_args: List[str] = Field(
        default_factory=lambda: [
            "--disable-auto-launch",
            "--disable-metadata",
            "--disable-comfy-compiler",
            "--disable-cuda-graphs",
        ]
    )
    # Cartella custom_nodes locale da cui copiare i custom node se presenti (ADR-003)
    local_custom_nodes_source: str = ""


class LinkingConfig(BaseModel):
    """Strategia di collegamento dei file modello al motore (ADR-001).

    - ``auto``: hardlink/symlink nello staging se possibile, altrimenti
      registrazione diretta della cartella sorgente in extra_model_paths.yaml;
    - ``registry``: solo staging (fallisce se il linking non è possibile);
    - ``direct``: solo registrazione diretta (zero scritture sui file modello).
    """

    mode: Literal["auto", "registry", "direct"] = "auto"


class H3OptimizationsConfig(BaseModel):
    fused_qkv: str = "auto"
    mlp_memory: str = "auto"
    chunk_rows: int = 4096
    preserve_precision: bool = True
    precision_mode: str = "Auto"
    qkv_streaming_mode: str = "Auto"
    embedding_memory_mode: str = "Auto"
    kitchen_v_memory_mode: str = "Standard"
    vbar_residency: str = "stock"
    video_attention_budget: float = 0.35
    denser_early_late_steps: bool = True


class DefaultsConfig(BaseModel):
    use_turbo_lora: bool = False
    lora_strength: float = 1.0
    steps_full: int = 20
    steps_turbo: int = 8
    sampler_name: str = "res_multistep"
    scheduler: str = "simple"
    denoise: float = 1.0
    aspect_ratio: str = "9:16 (Portrait Widescreen)"
    megapixels: float = 0.4
    duration_sec: float = 10.0
    fps: int = 24
    ref_image_size: str = "max"
    h3_optimizations: H3OptimizationsConfig = Field(default_factory=H3OptimizationsConfig)


class ModelProfileSpec(BaseModel):
    """Profilo modello selezionabile nella UI (slot + VRAM consigliata)."""

    slot: str
    fl2va_asset: str = ""
    label: str = ""
    vram: str = ""
    note: str = ""
    verified: bool = True


class RefResizeConfig(BaseModel):
    """Resize obbligatorio delle reference prima del nodo (regola H3)."""

    enabled: bool = True
    max_long_side: int = 1024
    max_megapixels: float = 1.0


class RulesConfig(BaseModel):
    """Regole fisse di generazione (documentate in docs/RULES.md)."""

    ref2va_only: bool = True
    text_encoder_device: str = "cpu"   # cpu | default
    cfg: float = 1.0
    attention_backend: str = "sage"    # sage | comfykitchen | default
    reserve_vram: float = 0.9
    ref_resize: RefResizeConfig = Field(default_factory=RefResizeConfig)


class VramTierSpec(BaseModel):
    """Preset per fascia VRAM (modello, VAE, risoluzione, limiti)."""

    label: str = ""
    profile: str = ""
    video_vae: str = ""
    resolution: str = ""
    megapixels: float = 0.4
    max_refs: int = 3
    max_frames: int = 158
    max_duration: float = 6.5


class PreviewConfig(BaseModel):
    """Anteprima di generazione a bassa risoluzione (VHS latent preview)."""

    enabled: bool = False
    max_size: int = 300
    method: str = "latent2rgb"
    sequence_limit: int = 8


class LongVideoConfig(BaseModel):
    """Video lunghi (durata estesa): valori predefiniti della catena di clip."""

    context_frames: int = 39            # sovrapposizione fra clip (17n+5; 39 = 1,625 s)
    warn_after_sec: float = 60.0        # oltre, la UI avvisa della possibile deriva; non e' un limite
    crf: int = 16                       # qualita' H.264 del video finale
    audio_crossfade_ms: float = 20.0
    keep_parts: bool = True             # conserva clip parziali e latenti (servono per riprendere e rigenerare)


class AIProviderSpec(BaseModel):
    """Configurazione di un singolo endpoint OpenAI-compatible (OpenAPI)."""

    id: str
    name: str
    base_url: str = "http://localhost:11434/v1"
    api_key: str = ""
    chat_model: str = ""
    vision_model: str = ""
    timeout_sec: float = 60.0


class AIPromptsConfig(BaseModel):
    """Prompt di sistema personalizzabili per l'integrazione LLM."""

    vision_describe: str = (
        "You are a visual director for MiniMax H3 video generation. Describe the image concisely in English "
        "(subject appearance, clothing, pose, key props, environment, lighting, colors). "
        "Describe only what is actually visible: never invent subjects or details that are not in the photo. "
        "The description is used verbatim in the video prompt, so make it precise and self-contained. "
        "Return only the description."
    )
    enhance_text: str = (
        "You are a prompt enhancer for MiniMax H3. Improve clarity, cinematic detail, and natural flow. "
        "If the field is spoken dialogue, keep the user's language and preserve any <chuckle>, <sighs>, <inhale>, <exhale>, <emm>, <whisper> tags. "
        "The context below describes the actual scene (setting, camera, lighting, style, action, spoken dialogue) and the reference images with their descriptions: "
        "use it so the improved text stays consistent with those contents and never contradicts them. "
        "If the field is the complete H3 prompt, keep the 6 required sections in order and preserve every <Picture N> tag and any <d>...</d> dialogue. "
        "Return only the improved text without quotes or explanations."
    )
    compose_ref2va: str = (
        "You are an expert MiniMax H3 Ref2VA prompt director. Given the JSON specification and reference descriptions, "
        "output a complete English prompt with the exact 6 sections in order:\n"
        "subject_definitions:\nsummary:\nretention_analysis:\ndetailed_description:\noverall_soundscape:\nnon_diegetic_music:\n"
        "The specification carries the scene (use, camera, lighting, style, music), the action, the extra notes, the spoken dialogue, "
        "the text overlays, the title tracks and the reference images with their descriptions: describe exactly those contents, "
        "never contradict them and never invent subjects that are not among the references. "
        "If baseline_prompt is present it was built locally from the same data with the correct tags and structure: "
        "keep its tags, retention values and shot timing, and improve only clarity and cinematic detail.\n"
        "Official H3 rules:\n"
        "- Tags: use <Picture N>, <Video N>, <Audio N> exactly as listed in the specification (numbering per type, in the given order); never renumber them.\n"
        "- summary: start with the task type in square brackets, e.g. [reference generation].\n"
        "- retention_analysis: one line per reference in the form '<Picture N> (appears in [Shot 1]): value - what is kept'. "
        "Visual values: fully_preserved, partially_preserved, attribute_transfer, weak_reference. "
        "Audio values: fully_copy, partially_copy, reference, weak_reference.\n"
        "- detailed_description: one paragraph per shot; from the second shot on start with '[Shot N] At MM:SS.mmm, ...' "
        "with increasing times inside the effective duration. Mark speakers as (S1), (S2) and put spoken lines inside <d>...</d>, "
        "keeping the user's language.\n"
        "- Respect the effective duration and the maximum number of shots given in the specification. "
        "Aim for 350-500 words. Return only the prompt, without markdown fences or comments."
    )
    compose_char_swap: str = (
        "You are an expert prompt writer for Viggle Remake (MiniMax-H3 Character Swap). "
        "Output ONLY the six-section English prompt in the exact order: "
        "subject_definitions:, summary:, retention_analysis:, detailed_description:, overall_soundscape:, non_diegetic_music:. "
        "Follow Viggle Remake rules strictly:\n"
        "1) subject_definitions: define <Video 1> (source video duration and action), <Picture 1> (target character reference), "
        "and <Subject 1> (detailed visual appearance from <Picture 1> replacing the original person in <Video 1>).\n"
        "2) summary: start with '[video editing + character replacement]' explaining that the original person in <Video 1> becomes <Subject 1> looking exactly as in <Picture 1>, keeping camera, motion, timing and setting.\n"
        "3) retention_analysis: list <Video 1> (source video editing): fully_preserved ..., <Picture 1> (appears in [Shot 1]): reference ..., and <Subject 1> (appears in [Shot 1]): fully_preserved ....\n"
        "4) detailed_description: describe the scene from 00:00.000 matching <Video 1>'s timing and camera, ending with: "
        "'In every frame, from the first to the last, the person in <Video 1> is this same character exactly as in <Picture 1>, with no trace of the original person. Only this character changes, and everything else stays as in <Video 1>.'\n"
        "5) overall_soundscape: 'The source soundtrack continues throughout.'\n"
        "6) non_diegetic_music: 'N/A'.\n"
        "If baseline_prompt is present, keep its structure and tags and improve only the visual description of the character."
    )
    mermaid_flow: str = (
        "Generate a clean Mermaid flowchart LR (no markdown fences, no HTML tags, quote node labels with parentheses) "
        "summarizing the video generation pipeline: inputs (<Picture N>), timing/shots/titles, audio/dialogue, and output settings."
    )


class AIConfig(BaseModel):
    """Configurazione globale AIMODE e provider LLM."""

    aimode: bool = False
    active_provider_id: str = "ollama_local"
    providers: List[AIProviderSpec] = Field(
        default_factory=lambda: [
            AIProviderSpec(
                id="ollama_local",
                name="Ollama Locale",
                base_url="http://localhost:11434/v1",
                api_key="",
                chat_model="qwen2.5:14b",
                vision_model="qwen2.5vl:7b",
            )
        ]
    )
    prompts: AIPromptsConfig = Field(default_factory=AIPromptsConfig)


class AppConfig(BaseModel):
    setup_completed: bool = False
    app_version: str = ""
    vram_override_gb: Optional[int] = None
    ram_override_gb: Optional[int] = None
    enable_nsfw: bool = False
    paths: PathsConfig = Field(default_factory=PathsConfig)
    model_assets: ModelAssetsConfig = Field(default_factory=ModelAssetsConfig)
    model_profiles: Dict[str, ModelProfileSpec] = Field(
        default_factory=lambda: {
            "standard": ModelProfileSpec(
                slot="unet_model",
                fl2va_asset="minimax_h3_fl2va_pruned_int8_convrot.safetensors",
                label="Standard · INT8 ConvRot (19,5 GB)",
                vram="6–24+ GB",
                note="Consigliato · più veloce e preciso su tutte le fasce",
            ),
            "compact_w6a8": ModelProfileSpec(
                slot="unet_model_fast",
                fl2va_asset="minimax_h3_fl2va_pruned_w6a8.safetensors",
                label="Compact · W6A8 (14,9 GB)",
                vram="6–8 GB",
                note="Risparmio VRAM (più lento di Standard)",
            ),
        }
    )
    preview: PreviewConfig = Field(default_factory=PreviewConfig)
    rules: RulesConfig = Field(default_factory=RulesConfig)
    long_video: LongVideoConfig = Field(default_factory=LongVideoConfig)
    ai: AIConfig = Field(default_factory=AIConfig)
    vram_tiers: Dict[str, VramTierSpec] = Field(
        default_factory=lambda: {
            "6gb": VramTierSpec(label="6 GB", profile="standard", video_vae="minimax_h3_video_vae_int8_convrot.safetensors", resolution="768x432", megapixels=0.35, max_refs=2, max_frames=124, max_duration=5.17),
            "8gb": VramTierSpec(label="8 GB", profile="standard", video_vae="minimax_h3_video_vae_int8_convrot.safetensors", resolution="864x480", megapixels=0.5, max_refs=4, max_frames=192, max_duration=8.0),
            "16gb": VramTierSpec(label="16+ GB", profile="standard", video_vae="minimax_h3_video_vae_fp16.safetensors", resolution="1344x768", megapixels=1.0, max_refs=9, max_frames=362, max_duration=15.08),
        }
    )
    network: NetworkConfig = Field(default_factory=NetworkConfig)
    engine: EngineConfig = Field(default_factory=EngineConfig)
    linking: LinkingConfig = Field(default_factory=LinkingConfig)
    defaults: DefaultsConfig = Field(default_factory=DefaultsConfig)


# Sottocartelle predefinite per percorso (usate dall'auto-riparazione)
_PATH_SUBDIRS = {
    "temp_download_dir": "temp_downloads",
    "output_dir": "outputs",
    "input_staging_dir": "data/inputs",
    "default_models_dir": "models",
}


def _default_config_path() -> Path:
    """Percorso di config.json: la variabile d'ambiente MINIMAX_CONFIG ha la precedenza.

    Usata dal setup portabile per operare sulla configurazione della cartella
    di installazione destinazione invece di quella del codice sorgente.
    """
    env_path = os.environ.get("MINIMAX_CONFIG")
    return Path(env_path) if env_path else CONFIG_FILE


class ConfigStore:
    """Caricamento, validazione e salvataggio atomico della configurazione."""

    def __init__(self, path: Optional[Path] = None):
        self.path = Path(path) if path else _default_config_path()
        self._config: AppConfig = self._load()

    def _load(self) -> AppConfig:
        if not self.path.exists():
            cfg = AppConfig()
            self.save(cfg)
            return cfg
        raw = json.loads(self.path.read_text(encoding="utf-8"))
        cfg = AppConfig.model_validate(raw)
        if self.path.parent == BASE_DIR:
            cfg = self._self_heal(cfg)
        changed = False
        if "fast" in cfg.model_profiles and "compact_w6a8" not in cfg.model_profiles:
            cfg.model_profiles["compact_w6a8"] = cfg.model_profiles.pop("fast")
            changed = True
        for legacy_p in ("ultra", "6gb", "8gb", "10gb"):
            if legacy_p in cfg.model_profiles:
                cfg.model_profiles.pop(legacy_p, None)
                changed = True
        std_p = cfg.model_profiles.get("standard")
        if std_p and not std_p.fl2va_asset:
            std_p.fl2va_asset = "minimax_h3_fl2va_pruned_int8_convrot.safetensors"
            changed = True
        cmp_p = cfg.model_profiles.get("compact_w6a8")
        if cmp_p and not cmp_p.fl2va_asset:
            cmp_p.fl2va_asset = "minimax_h3_fl2va_pruned_w6a8.safetensors"
            changed = True
        if "16gb" not in cfg.vram_tiers or "12gb" in cfg.vram_tiers:
            cfg.vram_tiers = AppConfig().vram_tiers
            changed = True
        if cfg.defaults.steps_full == 40:
            cfg.defaults.steps_full = 20
            changed = True
        h3o = cfg.defaults.h3_optimizations
        if (
            h3o.video_attention_budget == 0.15
            and h3o.vbar_residency == "2 blocks"
            and h3o.kitchen_v_memory_mode == "Lower VRAM (slower)"
        ):
            h3o.kitchen_v_memory_mode = "Standard"
            h3o.vbar_residency = "stock"
            h3o.video_attention_budget = 0.35
            changed = True
        if changed:
            self.save(cfg)
        return cfg

    def _self_heal(self, cfg: AppConfig) -> AppConfig:
        """Auto-riparazione percorsi per installazione portabile (ADR-008).

        Se config.json sta accanto al codice ma paths.install_dir indica
        un'altra cartella (copia/spostamento dell'albero portabile), riporta
        install_dir e i path derivati sotto la cartella corrente. I path
        personalizzati dall'utente (non sotto il vecchio install_dir) restano
        intatti, così come i path assoluti dei file modello.
        """
        if cfg.paths.install_dir == str(BASE_DIR):
            return cfg
        old = cfg.paths.install_dir.rstrip("\\/")
        changed = False
        for field, subdir in _PATH_SUBDIRS.items():
            value = getattr(cfg.paths, field).rstrip("\\/")
            if value == old:
                setattr(cfg.paths, field, str(BASE_DIR / subdir))
                changed = True
            elif value.lower().startswith((old.lower() + "\\", old.lower() + "/")):
                # Il percorso relativo puo' arrivare da un config.json Windows
                # ("data\\inputs") letto su Linux: si ricompone per parti.
                rel_parts = [p for p in value[len(old):].replace("\\", "/").split("/") if p]
                setattr(cfg.paths, field, str(BASE_DIR.joinpath(*rel_parts)))
                changed = True
        cfg.paths.install_dir = str(BASE_DIR)
        self.save(cfg)
        if changed:
            print(f"[config] percorsi riallineati alla cartella portabile {BASE_DIR}")
        return cfg

    @property
    def data(self) -> AppConfig:
        return self._config

    def reload(self) -> AppConfig:
        """Ricarica la configurazione da disco (dopo modifiche esterne)."""
        self._config = self._load()
        return self._config

    def save(self, cfg: Optional[AppConfig] = None) -> AppConfig:
        if cfg is not None:
            self._config = cfg
        tmp_path = self.path.with_suffix(".json.tmp")
        payload = json.dumps(self._config.model_dump(), indent=2, ensure_ascii=False)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with open(tmp_path, "w", encoding="utf-8") as f:
            f.write(payload)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_path, self.path)
        return self._config

    def patch(self, updates: Dict[str, Any]) -> AppConfig:
        merged = self._deep_merge(self._config.model_dump(), updates)
        validated = AppConfig.model_validate(merged)
        return self.save(validated)

    @staticmethod
    def _deep_merge(base: dict, override: dict) -> dict:
        result = dict(base)
        for k, v in override.items():
            if isinstance(v, dict) and isinstance(result.get(k), dict):
                result[k] = ConfigStore._deep_merge(result[k], v)
            else:
                result[k] = v
        return result


config_store = ConfigStore()