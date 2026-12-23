"""Video lunghi MiniMax H3: continuazione latente fra clip e unione finale.

Nodi usati da ``app/long_video.py`` (un prompt per clip, un prompt per l'unione):

- ``H3ChainContinue``: mette la coda video+audio della clip precedente in testa alla clip nuova,
  direttamente nei latenti (nessun passaggio VAE, quindi nessuna perdita).
- ``H3ChainSaveLatent``: salva i latenti completi della clip su disco (formato safetensors).
- ``H3ChainAssemble``: decodifica le clip una alla volta e scrive un unico MP4, codificato una sola volta.
- ``H3ChainConcat``: accoda i pezzi del Pass 2 (upscale/RIFE) senza ricodificarli.

La logica della coda allineata alla fase del VAE e delle maschere native segue l'approccio di
ComfyUI-MiniMaxH3-PrefixStream (https://github.com/knoic/ComfyUI-MiniMaxH3-PrefixStream, licenza MIT).

Perche' il taglio a meta' della sovrapposizione e' esatto con il VAE H3 standard: il decoder lavora a
blocchi di 5 latenti (17 frame) con 5 frame di raccordo. Il prefisso inizia sempre su un confine di blocco
ed e' identico nelle due clip, quindi fra il frame 5 e il frame ``contesto - 5`` le due decodifiche
coincidono con quella di un unico latente continuo.
"""

import json
import logging
import os
from fractions import Fraction

import av
import numpy as np
import torch

import comfy.model_management
import comfy.nested_tensor
import comfy.utils
import folder_paths
import node_helpers

_LOGGER = logging.getLogger("h3_long_video")

FPS = 24
AUDIO_HZ = 40
FRAME_PER_TOKEN = (1, 4, 4, 4, 4)
FORMAT_VERSION = "1"


# ------------------------------------------------------------------ griglia H3

def frames_of_steps(steps):
    """Frame coperti da ``steps`` latenti video a partire da un confine di blocco."""
    return sum(FRAME_PER_TOKEN[k % 5] for k in range(int(steps)))


def steps_of_frames(frames):
    """Latenti video di una durata sulla griglia 17n+5."""
    frames = int(frames)
    if frames < 5 or (frames - 5) % 17:
        raise ValueError(f"Durata non valida per MiniMax H3: {frames} frame (serve 17n+5)")
    return (frames - 5) // 17 * 5 + 2


def ticks_of_frames(frames):
    """Latenti audio (40 al secondo) della stessa durata, come nel nodo di MiniMax."""
    return round(int(frames) / FPS * AUDIO_HZ)


def tail_slice(source_steps, source_ticks, context_frames):
    """Intervalli (video, audio) della coda da riportare nella clip successiva."""
    steps = steps_of_frames(context_frames)
    if source_steps % 5 != 2:
        raise ValueError(f"Latente precedente fuori griglia: {source_steps} passi")
    if source_steps < steps:
        raise ValueError("La clip precedente e' piu' corta della sovrapposizione richiesta")
    ticks = ticks_of_frames(context_frames)
    if source_ticks < ticks:
        raise ValueError("L'audio della clip precedente e' piu' corto della sovrapposizione")
    return (source_steps - steps, source_steps), (source_ticks - ticks, source_ticks)


def audio_shift_sec(previous_frames, context_frames):
    """Scarto (< 1/40 s) fra coda audio copiata e tempo video: i latenti audio sono a passi di 25 ms."""
    a0 = ticks_of_frames(previous_frames) - ticks_of_frames(context_frames)
    return a0 / AUDIO_HZ - (previous_frames - context_frames) / FPS


# -------------------------------------------------------------------- percorsi

def _output_path(rel, must_exist=False):
    """Percorso assoluto dentro la cartella output del motore; rifiuta uscite dalla cartella."""
    base = os.path.realpath(folder_paths.get_output_directory())
    path = os.path.realpath(os.path.join(base, str(rel)))
    if os.path.commonpath([base, path]) != base or path == base:
        raise ValueError(f"Percorso fuori dalla cartella output: {rel}")
    if must_exist and not os.path.isfile(path):
        raise FileNotFoundError(f"File della catena non trovato: {rel}")
    return path


def _file_stamp(rel):
    try:
        st = os.stat(_output_path(rel))
        return f"{rel}:{st.st_mtime_ns}:{st.st_size}"
    except (OSError, ValueError):
        return float("nan")


def _streams(latent):
    samples = latent["samples"]
    if not getattr(samples, "is_nested", False):
        raise ValueError("Serve un latente video+audio di MiniMax H3")
    video, audio = samples.unbind()[:2]
    if video.ndim != 5 or video.shape[1] != 24 or audio.ndim != 4 or audio.shape[1] != 32:
        raise ValueError("Serve un latente video+audio di MiniMax H3")
    return video, audio


def _check_finite(tensor, label):
    if not bool(torch.isfinite(tensor).all()):
        # Stesso prefisso di h3_audio_fix: il worker riavvia il motore quando lo vede.
        raise ValueError(f"[H3 Integrity Guard] {label} contiene valori non finiti: file NON salvato.")


def _load_clip(rel):
    data = comfy.utils.load_torch_file(_output_path(rel, must_exist=True), safe_load=True)
    if "video" not in data or "audio" not in data:
        raise ValueError(f"Latente della catena non valido: {rel}")
    return data["video"], data["audio"]


# ---------------------------------------------------------------- continuazione

def native_mask_supported():
    """Il motore applica la maschera per singolo latente dentro il modello H3 (ComfyUI >= 0.35)."""
    try:
        import comfy.ldm.minimax.model as h3_model
        return hasattr(h3_model, "mask_row_values")
    except Exception:
        return False


def _expanded_mask(mask, like):
    if mask is None:
        return torch.ones((1, 1) + tuple(like.shape[2:]), dtype=torch.float32)
    return mask[:1, :1].float().expand((1, 1) + tuple(like.shape[2:])).clone().cpu()


def apply_latent_prefix(latent, prev_video, prev_audio, context_frames, carry_audio=True):
    """Copia la coda precedente in testa e la protegge con maschera 0 (video e, se richiesto, audio)."""
    video, audio = _streams(latent)
    if prev_video.shape[1] != video.shape[1] or prev_video.shape[3:] != video.shape[3:]:
        raise ValueError(
            "Risoluzione diversa fra le clip della catena: "
            f"{tuple(prev_video.shape[3:])} e {tuple(video.shape[3:])}"
        )
    (v0, v1), (a0, a1) = tail_slice(prev_video.shape[2], prev_audio.shape[-1], context_frames)
    steps, ticks = v1 - v0, a1 - a0
    if steps >= video.shape[2] or (carry_audio and ticks >= audio.shape[-1]):
        raise ValueError("La clip nuova deve essere piu' lunga della sovrapposizione")

    old = latent.get("noise_mask")
    old_v, old_a = old.unbind()[:2] if getattr(old, "is_nested", False) else (old, None)
    vmask, amask = _expanded_mask(old_v, video), _expanded_mask(old_a, audio)

    video = video.clone()
    video[:, :, :steps] = prev_video[:, :, v0:v1].to(video)
    vmask[:, :, :steps] = 0.0
    if carry_audio:
        audio = audio.clone()
        audio[..., :ticks] = prev_audio[..., a0:a1].to(audio)
        amask[..., :ticks] = 0.0
    return {
        **latent,
        "samples": comfy.nested_tensor.NestedTensor((video, audio)),
        "noise_mask": comfy.nested_tensor.NestedTensor((vmask, amask)),
    }


class H3ChainContinue:
    """Collega la clip nuova alla precedente."""

    @classmethod
    def INPUT_TYPES(cls):
        methods = ["mask", "guide"] if native_mask_supported() else ["guide"]
        return {
            "required": {
                "positive": ("CONDITIONING",),
                "latent": ("LATENT",),
                "previous": ("STRING", {"default": "", "tooltip": "Latente della clip precedente, relativo a output."}),
                "context_frames": ("INT", {"default": 39, "min": 5, "max": 345, "step": 17}),
                "method": (methods, {"tooltip": "mask: coda copiata e bloccata nei latenti. "
                                                "guide: coda usata come keyframe pulito a inizio clip."}),
                "carry_audio": ("BOOLEAN", {"default": True}),
            }
        }

    RETURN_TYPES = ("CONDITIONING", "LATENT")
    RETURN_NAMES = ("positive", "latent")
    FUNCTION = "run"
    CATEGORY = "H3 Studio/video lunghi"

    @classmethod
    def IS_CHANGED(cls, previous="", **kwargs):
        return _file_stamp(previous)

    def run(self, positive, latent, previous, context_frames, method, carry_audio):
        prev_video, prev_audio = _load_clip(previous)
        if method == "mask":
            return (positive, apply_latent_prefix(latent, prev_video, prev_audio, context_frames, carry_audio))

        video, _ = _streams(latent)
        if prev_video.shape[3:] != video.shape[3:]:
            raise ValueError("Risoluzione diversa fra le clip della catena")
        (v0, v1), (a0, a1) = tail_slice(prev_video.shape[2], prev_audio.shape[-1], context_frames)
        guide = {"resolved_frame_index": 0, "latent": prev_video[:, :, v0:v1].clone()}
        if carry_audio:
            guide["audio_latent"] = prev_audio[..., a0:a1].clone()
        guides = [guide] + list(positive[0][1].get("minimax_keyframes", []))
        return (node_helpers.conditioning_set_values(positive, {"minimax_keyframes": guides}), latent)


class H3ChainSaveLatent:
    """Salva i latenti della clip: servono alla clip dopo, all'unione e alla ripresa."""

    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {"samples": ("LATENT",), "path": ("STRING", {"default": ""})}}

    RETURN_TYPES = ()
    FUNCTION = "run"
    OUTPUT_NODE = True
    CATEGORY = "H3 Studio/video lunghi"

    @classmethod
    def IS_CHANGED(cls, **kwargs):
        return float("nan")

    def run(self, samples, path):
        import safetensors.torch

        video, audio = _streams(samples)
        video = video[:1].detach().float().cpu().contiguous()
        audio = audio[:1].detach().float().cpu().contiguous()
        _check_finite(video, "Latente video")
        _check_finite(audio, "Latente audio")
        dst = _output_path(path)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        tmp = dst + ".tmp"
        meta = {"format": "h3_long_video", "version": FORMAT_VERSION, "frames": str(frames_of_steps(video.shape[2]))}
        safetensors.torch.save_file({"video": video, "audio": audio}, tmp, metadata=meta)
        os.replace(tmp, dst)
        return {"ui": {"h3_latent": [{"path": path, "frames": frames_of_steps(video.shape[2])}]}}


# ----------------------------------------------------------------------- unione

def cut_points(clips):
    """Frame assoluto da cui ogni clip entra nel video finale, piu' la fine."""
    cuts = [0]
    for clip in clips[1:]:
        overlap = int(clip.get("overlap") or 0)
        cuts.append(int(clip["start_frame"]) + overlap // 2)
    last = clips[-1]
    cuts.append(int(last["start_frame"]) + int(last["frames"]))
    if any(b <= a for a, b in zip(cuts, cuts[1:])):
        raise ValueError("Catena non valida: tagli non crescenti")
    return cuts


def _read_audio(wave, start, count, step=1.0):
    """Legge ``count`` campioni da ``start`` (anche frazionario), con interpolazione lineare se serve."""
    n = wave.shape[-1]
    pos = np.asarray(start, dtype=np.float64) + np.arange(count, dtype=np.float64) * step
    return np.stack([np.interp(pos, np.arange(n), ch, left=0.0, right=0.0) for ch in wave]).astype(np.float32)


def place_audio(master, waves, clips, cuts, rate, crossfade_ms=20.0):
    """Mette l'audio delle clip sulla linea del tempo assoluta.

    Nelle continuazioni la coda copiata puo' essere sfasata di meno di 25 ms rispetto al video: si parte
    allineati al suono precedente e si recupera lo scarto entro la fine della sovrapposizione.
    """
    half = max(1, int(round(crossfade_ms / 2000.0 * rate)))
    for i, (clip, wave) in enumerate(zip(clips, waves)):
        t0 = int(round(clip["start_frame"] / FPS * rate))
        begin = int(round(cuts[i] / FPS * rate))
        end = int(round(cuts[i + 1] / FPS * rate))
        joined_in = i > 0 and int(clip.get("overlap") or 0) > 0
        joined_out = i + 1 < len(clips) and int(clips[i + 1].get("overlap") or 0) > 0
        lo = begin - half if joined_in else begin
        hi = min(end + half if joined_out else end, master.shape[-1])
        part = _read_audio(wave, lo - t0, hi - lo)
        if joined_in:
            overlap = int(clip["overlap"])
            shift = audio_shift_sec(int(clips[i - 1]["frames"]), overlap) * rate
            ramp_end = min(int(round(overlap / FPS * rate)) - (lo - t0), hi - lo)
            if clip.get("carry_audio", True) and abs(shift) > 0.5 and ramp_end > 2 * half:
                k = np.arange(ramp_end, dtype=np.float64)
                hold = 2 * half
                fade = np.clip((ramp_end - k) / (ramp_end - hold), 0.0, 1.0)
                pos = (lo - t0) + k - shift * fade
                grid = np.arange(wave.shape[-1])
                part[:, :ramp_end] = np.stack([np.interp(pos, grid, ch) for ch in wave])
        n = hi - lo
        gain = np.ones(n, dtype=np.float32)
        fade_len = min(2 * half, n // 2)
        curve = (np.arange(fade_len, dtype=np.float32) + 0.5) / fade_len
        if i > 0:
            gain[:fade_len] *= curve
        if i + 1 < len(clips):
            gain[-fade_len:] *= curve[::-1]
        master[:, lo:hi] += part * gain
    return master


def _seam_metrics(prev_frames, frames):
    """Salto fra fotogrammi alla giunzione, rapportato al movimento normale vicino (1 = nessun salto)."""
    seq = torch.cat([prev_frames, frames]).float()
    if seq.shape[0] < 4:
        return None
    delta = (seq[1:] - seq[:-1]).abs().mean(dim=(1, 2, 3))
    at = prev_frames.shape[0] - 1
    around = torch.cat([delta[:at], delta[at + 1:]])
    return round(float(delta[at] / around.median().clamp(min=1e-5)), 3)


class H3ChainAssemble:
    """Decodifica i latenti clip per clip e scrive il video unico."""

    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "vae": ("VAE",),
                "audio_vae": ("VAE",),
                "clips": ("STRING", {"multiline": True, "default": "[]"}),
                "path": ("STRING", {"default": "long_video.mp4"}),
                "crf": ("INT", {"default": 16, "min": 0, "max": 40}),
                "audio_crossfade_ms": ("FLOAT", {"default": 20.0, "min": 1.0, "max": 200.0}),
            }
        }

    RETURN_TYPES = ()
    FUNCTION = "run"
    OUTPUT_NODE = True
    CATEGORY = "H3 Studio/video lunghi"

    @classmethod
    def IS_CHANGED(cls, **kwargs):
        return float("nan")

    def run(self, vae, audio_vae, clips, path, crf, audio_crossfade_ms):
        clips = json.loads(clips)
        if not clips:
            raise ValueError("Nessuna clip da unire")
        cuts = cut_points(clips)
        total = cuts[-1]
        dst = _output_path(path)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        pbar = comfy.utils.ProgressBar(total)

        # Audio: prima tutte le clip, poi un solo guadagno per l'intero video. VAEDecodeAudio normalizza
        # ogni clip per conto suo e creerebbe gradini di volume alle giunzioni.
        rate = int(getattr(audio_vae, "audio_sample_rate_output", None) or getattr(audio_vae, "audio_sample_rate", 32000))
        waves = []
        for clip in clips:
            video, audio = _load_clip(clip["path"])
            if frames_of_steps(video.shape[2]) != int(clip["frames"]):
                raise ValueError(f"Latente {clip['path']}: durata diversa da quella pianificata")
            wave = audio_vae.decode(audio).movedim(-1, 1)[0].float().cpu()
            _check_finite(wave, "Audio")
            waves.append(wave.numpy())
            del video, audio
        master = np.zeros((waves[0].shape[0], int(round(total / FPS * rate))), dtype=np.float32)
        place_audio(master, waves, clips, cuts, rate, audio_crossfade_ms)
        del waves
        master /= max(1.0, float(master.std()) * 5.0)
        np.clip(master, -1.0, 1.0, out=master)

        report = []
        tmp = dst + ".tmp.mp4"
        try:
            with av.open(tmp, mode="w", options={"movflags": "faststart"}) as out:
                writer = None
                tail = None
                for i, clip in enumerate(clips):
                    comfy.model_management.throw_exception_if_processing_interrupted()
                    latent, _ = _load_clip(clip["path"])
                    frames = vae.decode(latent)
                    frames = frames.reshape((-1,) + tuple(frames.shape[-3:]))[..., :3]
                    if frames.shape[0] < int(clip["frames"]):
                        raise ValueError(f"Clip {i + 1}: decodificati {frames.shape[0]} frame su {clip['frames']}")
                    start = int(clip["start_frame"])
                    use = frames[cuts[i] - start:cuts[i + 1] - start]
                    _check_finite(use, f"Video della clip {i + 1}")
                    if tail is not None:
                        overlap = int(clip.get("overlap") or 0)
                        entry = {"clip": i + 1, "at_sec": round(cuts[i] / FPS, 3), "join_ratio": _seam_metrics(tail, use[:9].cpu())}
                        if overlap:
                            # primo fotogramma davvero nuovo: qui si vede se il modello ha "saltato"
                            entry["new_content_ratio"] = _seam_metrics(
                                frames[overlap - 8:overlap].cpu(), frames[overlap:overlap + 9].cpu())
                        rgb_a, rgb_b = tail.mean(dim=(0, 1, 2)), use[-9:].float().mean(dim=(0, 1, 2)).cpu()
                        entry["rgb_drift"] = [round(float(x) * 255, 2) for x in (rgb_b - rgb_a)]
                        report.append(entry)
                    if writer is None:
                        writer = _Writer(out, use.shape[2], use.shape[1], crf, master, rate)
                    for frame in use:
                        writer.add(frame)
                        pbar.update(1)
                    tail = use[-9:].float().cpu().clone()
                    del frames, use, latent
                writer.close()
            os.replace(tmp, dst)
        finally:
            if os.path.exists(tmp):
                os.remove(tmp)
        rel = os.path.relpath(dst, os.path.realpath(folder_paths.get_output_directory()))
        sub, name = os.path.split(rel)
        _LOGGER.info("Video lungo: %d clip, %d frame, giunzioni %s", len(clips), total, report)
        return {"ui": {"images": [{"filename": name, "subfolder": sub, "type": "output"}], "animated": (True,),
                       "h3_seams": report}}


class _Writer:
    """H.264 + AAC interlacciati; stessi colori dei video salvati dal motore (BT.709)."""

    def __init__(self, out, width, height, crf, audio, rate):
        self.out, self.audio, self.rate = out, audio, rate
        self.video = out.add_stream("libx264", rate=Fraction(FPS))
        self.video.width, self.video.height, self.video.pix_fmt = width, height, "yuv420p"
        self.video.options = {"crf": str(int(crf)), "preset": "medium"}
        self._bt709(self.video.codec_context)
        self.track = out.add_stream("aac", rate=rate, layout="stereo" if audio.shape[0] == 2 else "mono")
        self.track.bit_rate = 192000
        self.count = 0
        self.sent = 0

    @staticmethod
    def _bt709(obj):
        obj.colorspace, obj.color_primaries, obj.color_trc, obj.color_range = 1, 1, 1, 1

    def add(self, frame):
        img = (frame * 255).clamp(0, 255).byte().cpu().numpy()
        vf = av.VideoFrame.from_ndarray(img, format="rgb24").reformat(format="yuv420p", dst_colorspace=1)
        self._bt709(vf)
        vf.pts, vf.time_base = self.count, Fraction(1, FPS)
        self.out.mux(self.video.encode(vf))
        self.count += 1
        self._audio_until(int(self.count / FPS * self.rate))

    def _audio_until(self, sample, flush=False):
        size = 1024
        sample = min(sample, self.audio.shape[1])
        while self.sent < self.audio.shape[1] and (self.sent + size <= sample or flush):
            chunk = np.ascontiguousarray(self.audio[:, self.sent:self.sent + size])
            af = av.AudioFrame.from_ndarray(chunk, format="fltp", layout="stereo" if chunk.shape[0] == 2 else "mono")
            af.sample_rate, af.pts, af.time_base = self.rate, self.sent, Fraction(1, self.rate)
            self.out.mux(self.track.encode(af))
            self.sent += chunk.shape[1]

    def close(self):
        self.out.mux(self.video.encode(None))
        self._audio_until(self.audio.shape[1], flush=True)
        self.out.mux(self.track.encode(None))


class H3ChainConcat:
    """Accoda MP4 con la stessa codifica (pezzi del Pass 2) e aggiunge l'audio del video originale."""

    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "parts": ("STRING", {"multiline": True, "default": "[]"}),
                "audio_from": ("STRING", {"default": ""}),
                "path": ("STRING", {"default": "joined.mp4"}),
            }
        }

    RETURN_TYPES = ()
    FUNCTION = "run"
    OUTPUT_NODE = True
    CATEGORY = "H3 Studio/video lunghi"

    @classmethod
    def IS_CHANGED(cls, **kwargs):
        return float("nan")

    def run(self, parts, audio_from, path):
        parts = [_output_path(p, must_exist=True) for p in json.loads(parts)]
        if not parts:
            raise ValueError("Nessun pezzo da accodare")
        dst = _output_path(path)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        tmp = dst + ".tmp.mp4"
        try:
            concat_mp4(parts, _output_path(audio_from, must_exist=True) if audio_from else None, tmp)
            os.replace(tmp, dst)
        finally:
            if os.path.exists(tmp):
                os.remove(tmp)
        rel = os.path.relpath(dst, os.path.realpath(folder_paths.get_output_directory()))
        sub, name = os.path.split(rel)
        return {"ui": {"images": [{"filename": name, "subfolder": sub, "type": "output"}], "animated": (True,)}}


def concat_mp4(parts, audio_from, dst):
    """Copia i pacchetti video uno dopo l'altro (nessuna ricodifica) e interlaccia l'audio."""
    audio_in = av.open(audio_from) if audio_from else None
    try:
        with av.open(dst, mode="w", options={"movflags": "faststart"}) as out:
            video_out, frame_ticks, offset = None, 0, 0
            packets = iter(())
            pending = None
            audio_out = None
            for part in parts:
                comfy.model_management.throw_exception_if_processing_interrupted()
                with av.open(part) as src:
                    stream = src.streams.video[0]
                    if video_out is None:
                        video_out = out.add_stream_from_template(stream)
                        base, rate = stream.time_base, stream.average_rate
                        video_out.time_base = base
                        frame_ticks = 1 / (rate * base)
                        if audio_in is not None and audio_in.streams.audio:
                            a_in = audio_in.streams.audio[0]
                            audio_out = out.add_stream_from_template(a_in)
                            packets = (p for p in audio_in.demux(a_in) if p.dts is not None)
                            pending = next(packets, None)
                    elif (stream.width, stream.height, stream.time_base, stream.average_rate) != (
                            video_out.width, video_out.height, base, rate):
                        raise ValueError("I pezzi del Pass 2 hanno formati diversi")
                    count, first = 0, None
                    for packet in src.demux(stream):
                        if packet.dts is None:
                            continue
                        if first is None:
                            # il primo fotogramma visibile di ogni pezzo e' un IDR con pts minimo
                            first = packet.pts
                        shift = int(round(offset * frame_ticks)) - first
                        packet.pts += shift
                        packet.dts += shift
                        packet.stream = video_out
                        now = float(packet.dts * base)
                        while pending is not None and float(pending.dts * pending.time_base) <= now:
                            pending.stream = audio_out
                            out.mux(pending)
                            pending = next(packets, None)
                        out.mux(packet)
                        count += 1
                    offset += count
            while pending is not None:
                pending.stream = audio_out
                out.mux(pending)
                pending = next(packets, None)
    finally:
        if audio_in is not None:
            audio_in.close()


class H3ChainTrim:
    """Tiene un intervallo di fotogrammi (il Pass 2 a pezzi scarta il fotogramma di raccordo)."""

    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {"images": ("IMAGE",), "count": ("INT", {"default": 1, "min": 1, "max": 1000000})}}

    RETURN_TYPES = ("IMAGE",)
    FUNCTION = "run"
    CATEGORY = "H3 Studio/video lunghi"

    def run(self, images, count):
        if images.shape[0] < count:
            raise ValueError(f"Pass 2: prodotti {images.shape[0]} fotogrammi, attesi almeno {count}")
        return (images[:count],)


NODE_CLASS_MAPPINGS = {
    "H3ChainContinue": H3ChainContinue,
    "H3ChainSaveLatent": H3ChainSaveLatent,
    "H3ChainAssemble": H3ChainAssemble,
    "H3ChainConcat": H3ChainConcat,
    "H3ChainTrim": H3ChainTrim,
}
NODE_DISPLAY_NAME_MAPPINGS = {
    "H3ChainContinue": "H3 Studio · Continua dalla clip precedente",
    "H3ChainSaveLatent": "H3 Studio · Salva latenti clip",
    "H3ChainAssemble": "H3 Studio · Unisci clip dai latenti",
    "H3ChainConcat": "H3 Studio · Accoda pezzi Pass 2",
    "H3ChainTrim": "H3 Studio · Taglia fotogrammi",
}
