"""Fix runtime per AudioStream/AAC e Integrity Guard pre-muxing in SaveVideo.

1. Chunking deterministico con ``av.AudioFifo`` quando ``frame_size > 0`` (es. AAC = 1024),
   evitando errori PyAV con tensori audio lunghi emessi da ``MiniMaxH3AudioVAE``.
2. Integrity Guard prima di aprire/scrivere il container MP4 in ``VideoFromComponents.save_to``
   e prima di ``AudioStream.encode``: rifiuta con errore esplicito qualsiasi tensore
   ``NaN`` / ``±Inf`` invece di mascherarlo con silenzio o lasciare file neri/corrotti su disco
   con ``avcodec_send_frame() returned 22``.
"""

from fractions import Fraction
import logging

import av
import av.audio.stream
import numpy as np

NODE_CLASS_MAPPINGS = {}
NODE_DISPLAY_NAME_MAPPINGS = {}

_PATCHED_ENCODE_ATTR = "_h3_audio_fifo_patched"
_PATCHED_SAVE_ATTR = "_h3_video_integrity_patched"
_LOGGER = logging.getLogger("h3_audio_fix")


def _check_finite_array(arr: np.ndarray, label: str) -> None:
    """Solleva ValueError se l'array numpy contiene NaN o +/-Inf (nessun bypass)."""
    if arr.size == 0 or not np.issubdtype(arr.dtype, np.floating):
        return
    finite_mask = np.isfinite(arr)
    if bool(finite_mask.all()):
        return
    total = int(arr.size)
    non_finite = int(total - int(finite_mask.sum()))
    raise ValueError(
        f"[H3 Integrity Guard] {label} contiene {non_finite}/{total} valori non finiti (NaN/Inf). "
        "File corrotto NON salvato: verificare log GPU/driver o ridurre risoluzione/budget VRAM."
    )


def _check_finite_audio_frame(frame: av.AudioFrame) -> None:
    """Verifica che tutti i piani di un av.AudioFrame siano finiti prima dell'encoder."""
    arr = frame.to_ndarray()
    _check_finite_array(arr, "Frame audio")


def _check_finite_tensor(tensor, label: str) -> None:
    """Verifica che un torch.Tensor non contenga NaN/Inf senza copie inutili su host."""
    import torch

    if tensor is None or not isinstance(tensor, torch.Tensor) or tensor.numel() == 0:
        return
    if not tensor.is_floating_point():
        return
    if bool(torch.isfinite(tensor).all().item()):
        return
    total = int(tensor.numel())
    n_nan = int(torch.isnan(tensor).sum().item())
    n_inf = int(torch.isinf(tensor).sum().item())
    raise ValueError(
        f"[H3 Integrity Guard] Tensore {label} non valido ({n_nan} NaN, {n_inf} Inf su {total} elementi). "
        "Anomalia numerica o errore GPU durante sampling/VAE: file corrotto NON salvato."
    )


def _install_audio_fifo_patch() -> None:
    """Applica monkey-patch idempotente a AudioStream.encode per validazione NaN e chunking AudioFifo."""
    cls = av.audio.stream.AudioStream
    if getattr(cls, _PATCHED_ENCODE_ATTR, False):
        return

    orig_encode = cls.encode

    def _patched_encode(self, frame=None):
        if frame is None:
            return orig_encode(self, None)

        _check_finite_audio_frame(frame)

        frame_size = getattr(self.codec_context, "frame_size", 0) or 0
        if frame_size <= 0 or frame.samples <= frame_size:
            return orig_encode(self, frame)

        if frame.samples == 0:
            return []

        sample_rate = frame.sample_rate or self.codec_context.sample_rate
        fifo = av.AudioFifo()
        fifo.write(frame)

        packets = []
        pts = frame.pts if frame.pts is not None else 0

        while fifo.samples >= frame_size:
            chunk = fifo.read(frame_size, partial=False)
            chunk.sample_rate = sample_rate
            chunk.time_base = Fraction(1, sample_rate)
            chunk.pts = pts
            pts += chunk.samples
            packets.extend(orig_encode(self, chunk))

        if fifo.samples > 0:
            tail = fifo.read(frame_size, partial=True)
            tail.sample_rate = sample_rate
            tail.time_base = Fraction(1, sample_rate)
            tail.pts = pts
            packets.extend(orig_encode(self, tail))

        return packets

    cls.encode = _patched_encode
    setattr(cls, _PATCHED_ENCODE_ATTR, True)


def _install_video_save_guard() -> None:
    """Valida finitudine di immagini/audio in VideoFromComponents.save_to prima di aprire il file MP4."""
    try:
        from comfy_api.latest._input_impl import video_types
    except Exception as exc:
        _LOGGER.debug("VideoFromComponents guard non installato (contesto standalone): %s", exc)
        return

    cls = getattr(video_types, "VideoFromComponents", None)
    if cls is None or getattr(cls, _PATCHED_SAVE_ATTR, False):
        return

    orig_save_to = cls.save_to

    def _guarded_save_to(self, *args, **kwargs):
        comp = self.get_components()
        _check_finite_tensor(getattr(comp, "images", None), "video (images)")
        _check_finite_tensor(getattr(comp, "alpha", None), "video (alpha)")
        audio = getattr(comp, "audio", None)
        if isinstance(audio, dict):
            _check_finite_tensor(audio.get("waveform"), "audio (waveform)")
        return orig_save_to(self, *args, **kwargs)

    cls.save_to = _guarded_save_to
    setattr(cls, _PATCHED_SAVE_ATTR, True)


def install_all_guards() -> None:
    """Installa tutti i guard in modo idempotente."""
    _install_audio_fifo_patch()
    _install_video_save_guard()


install_all_guards()
