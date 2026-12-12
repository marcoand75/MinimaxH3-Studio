"""Test dell'integrità audio/video in h3_audio_fix (AudioFifo + Guard NaN/Inf senza bypass)."""

from fractions import Fraction
import sys
import tempfile
from pathlib import Path

import av
import numpy as np
import torch

BASE_DIR = Path(__file__).resolve().parent.parent
COMFY_DIR = BASE_DIR / "engine" / "ComfyUI"
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from app.bootstrap_engine import sync_bundled_custom_nodes  # noqa: E402
import app.custom_nodes.h3_audio_fix as h3_audio_fix  # noqa: E402

if (COMFY_DIR / "comfy_api").is_dir() and str(COMFY_DIR) not in sys.path:
    sys.path.append(str(COMFY_DIR))

FAILURES = []


def check(name: str, cond: bool, detail: str = "") -> None:
    status = "PASS" if cond else "FAIL"
    print(f"[{status}] {name}" + (f" — {detail}" if detail else ""))
    if not cond:
        FAILURES.append(name)


def main() -> int:
    # 1. Sync custom node verso engine/ComfyUI
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_comfy = Path(tmpdir)
        synced = sync_bundled_custom_nodes(tmp_comfy)
        dst = tmp_comfy / "custom_nodes" / "h3_audio_fix" / "__init__.py"
        check("sync_bundled_custom_nodes copia h3_audio_fix", dst.is_file() and len(synced) >= 1, str(synced))

    # 2. AudioStream.encode chunking su frame lungo valido (> 1024 samples)
    with tempfile.TemporaryDirectory() as tmpdir:
        mp4_ok = Path(tmpdir) / "ok.mp4"
        t = np.linspace(0, 0.5, 16000, dtype=np.float32)
        wave = np.stack([0.2 * np.sin(2 * np.pi * 440 * t), 0.2 * np.sin(2 * np.pi * 660 * t)], axis=0)
        with av.open(str(mp4_ok), mode="w") as out:
            astream = out.add_stream("aac", rate=32000, layout="stereo")
            fr = av.AudioFrame.from_ndarray(np.ascontiguousarray(wave), format="fltp", layout="stereo")
            fr.sample_rate = 32000
            fr.pts = 0
            out.mux(astream.encode(fr))
            out.mux(astream.encode(None))
        with av.open(str(mp4_ok)) as inp:
            check(
                "AudioFifo chunking AAC valido (16000 samples)",
                len(inp.streams.audio) == 1 and inp.streams.audio[0].frames > 10,
                f"frames={inp.streams.audio[0].frames}",
            )

        # 3. AudioStream.encode rifiuta NaN prima di avcodec_send_frame (niente silent bypass)
        mp4_nan = Path(tmpdir) / "nan_audio.mp4"
        wave_nan = wave.copy()
        wave_nan[0, 100] = np.nan
        raised = False
        with av.open(str(mp4_nan), mode="w") as out:
            astream = out.add_stream("aac", rate=32000, layout="stereo")
            fr_nan = av.AudioFrame.from_ndarray(np.ascontiguousarray(wave_nan), format="fltp", layout="stereo")
            fr_nan.sample_rate = 32000
            fr_nan.pts = 0
            try:
                astream.encode(fr_nan)
            except ValueError as exc:
                raised = "H3 Integrity Guard" in str(exc)
        check("AudioStream.encode rifiuta frame NaN con Integrity Guard", raised)

    # 4. VideoFromComponents.save_to guard (se ComfyUI core presente)
    if (COMFY_DIR / "comfy_api").is_dir():
        from comfy_api.latest._input_impl.video_types import VideoComponents, VideoContainer, VideoCodec, VideoFromComponents

        h3_audio_fix.install_all_guards()
        with tempfile.TemporaryDirectory() as tmpdir:
            imgs = torch.zeros((5, 64, 64, 3), dtype=torch.float32)
            aud_ok = {"waveform": torch.zeros((1, 2, 6667), dtype=torch.float32), "sample_rate": 32000}
            vid_ok = VideoFromComponents(VideoComponents(images=imgs, audio=aud_ok, frame_rate=Fraction(24)))
            p_ok = Path(tmpdir) / "clean.mp4"
            vid_ok.save_to(str(p_ok), format=VideoContainer.MP4, codec=VideoCodec.H264)
            check("VideoFromComponents.save_to salva MP4 pulito se finito", p_ok.is_file() and p_ok.stat().st_size > 0)

            aud_bad = {"waveform": torch.full((1, 2, 6667), float("nan"), dtype=torch.float32), "sample_rate": 32000}
            vid_bad = VideoFromComponents(VideoComponents(images=imgs, audio=aud_bad, frame_rate=Fraction(24)))
            p_bad = Path(tmpdir) / "corrupt_audio.mp4"
            err_msg = ""
            try:
                vid_bad.save_to(str(p_bad), format=VideoContainer.MP4, codec=VideoCodec.H264)
            except ValueError as exc:
                err_msg = str(exc)
            check(
                "save_to blocca audio NaN PRIMA di scrivere file su disco",
                "H3 Integrity Guard" in err_msg and not p_bad.exists(),
                err_msg,
            )

            imgs_bad = imgs.clone()
            imgs_bad[0, 0, 0, 0] = float("nan")
            vid_img_bad = VideoFromComponents(VideoComponents(images=imgs_bad, audio=aud_ok, frame_rate=Fraction(24)))
            p_img_bad = Path(tmpdir) / "corrupt_img.mp4"
            err_img = ""
            try:
                vid_img_bad.save_to(str(p_img_bad), format=VideoContainer.MP4, codec=VideoCodec.H264)
            except ValueError as exc:
                err_img = str(exc)
            check(
                "save_to blocca video NaN PRIMA di scrivere file su disco",
                "H3 Integrity Guard" in err_img and not p_img_bad.exists(),
                err_img,
            )

    print()
    if FAILURES:
        print(f"RISULTATO: {len(FAILURES)} FAIL — {FAILURES}")
        return 1
    print("RISULTATO: tutti i check PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
