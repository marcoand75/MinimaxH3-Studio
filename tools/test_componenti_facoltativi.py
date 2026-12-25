"""Prove reali di CrispVAE e AnyFlow 2.0: avviale con l'app aperta. Usa la GPU.

    python tools/test_componenti_facoltativi.py                    elenco delle prove
    python tools/test_componenti_facoltativi.py --run all --image C:\\foto\\a.png

Prima installa i due componenti da Configurazione, Componenti facoltativi, e riavvia il motore.
Stesso prompt, stesso seed e 5 secondi per tutte le prove: cambia un solo elemento alla volta.
Rapporto in outputs/test_componenti_facoltativi/, con il picco di VRAM letto da nvidia-smi.
"""

import argparse
import json
import subprocess
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_video_lunghi import PROMPT, ROOT, SPEECH, call, finish  # noqa: E402

TURBO = {"quality_mode": "superdraft", "use_turbo_lora": True, "steps": 4, "sampler_name": "euler", "scheduler": "simple"}
ANYFLOW = {**TURBO, "quality_mode": "anyflow", "accelerator": "anyflow2"}

# id: (descrizione, scelte, usa l'immagine)
TESTS = {
    "T1": ("Solo testo, Turbo 4 step, VAE INT8 (riferimento)", {**TURBO, "video_vae_mode": "int8"}, False),
    "T2": ("Solo testo, Turbo 4 step, CrispVAE", {**TURBO, "video_vae_mode": "crisp"}, False),
    "T3": ("Solo testo, AnyFlow 2.0, VAE INT8", {**ANYFLOW, "video_vae_mode": "int8"}, False),
    "T4": ("Con immagine, Turbo 4 step, VAE INT8 (riferimento)", {**TURBO, "video_vae_mode": "int8"}, True),
    "T5": ("Con immagine, AnyFlow 2.0, CrispVAE", {**ANYFLOW, "video_vae_mode": "crisp"}, True),
}


class PeakVram:
    """Massimo di memoria GPU occupata (tutti i programmi) durante la prova, in MB."""

    def __enter__(self):
        self.peak, self._stop = None, threading.Event()
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()
        return self

    def _loop(self):
        while not self._stop.wait(1.0):
            try:
                out = subprocess.run(["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
                                     capture_output=True, text=True, timeout=10).stdout
                self.peak = max(self.peak or 0, int(out.split()[0]))
            except (OSError, ValueError, IndexError, subprocess.SubprocessError):
                return

    def __exit__(self, *exc):
        self._stop.set()
        self._thread.join(timeout=12)


def run(key, args):
    _, choices, with_image = TESTS[key]
    if with_image and not args.image:
        raise RuntimeError("serve --image")
    overrides = {"quality_preset": "", "megapixels": args.mp, "duration_sec": 5.0, "duration_mode": "preset",
                 "seed": 1234, "aspect_ratio": "9:16 (Portrait Widescreen)",
                 "arch_mode": "ref2va" if with_image else "fl2va", **choices}
    refs = [{"local_path": str(Path(args.image).resolve())}] if with_image else []
    with PeakVram() as vram:
        job_id = call("POST", "/api/v1/generate",
                      {"prompt": PROMPT + SPEECH, "ref_images": refs, "overrides": overrides})["job_id"]
        print(f"  job {job_id}")
        job = finish(job_id)
    used = (job.get("overrides") or {}).get("_resolved") or {}
    return {"job_id": job_id, "vram_max_mb": vram.peak, "lora": used.get("turbo_lora"), "vae": used.get("video_vae"),
            "avvisi": job.get("note"), "video": job.get("output_video_path")}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--run")
    ap.add_argument("--image")
    ap.add_argument("--mp", type=float, default=0.4, help="megapixel (predefinito 0.4)")
    args = ap.parse_args()
    if not args.run:
        print(__doc__)
        for key, (text, _, _) in TESTS.items():
            print(f"  {key}  {text}")
        return 0
    ids = list(TESTS) if args.run == "all" else [t.strip().upper() for t in args.run.split(",")]
    unknown = [t for t in ids if t not in TESTS]
    if unknown:
        ap.error(f"prove sconosciute: {unknown}")
    out = ROOT / "outputs" / "test_componenti_facoltativi"
    out.mkdir(parents=True, exist_ok=True)
    report = out / f"report_{time.strftime('%Y%m%d_%H%M%S')}.json"
    results, failed = {}, 0
    for key in ids:
        print(f"== {key}: {TESTS[key][0]}")
        started = time.time()
        try:
            results[key] = {"esito": "ok", **run(key, args)}
        except Exception as exc:
            failed += 1
            results[key] = {"esito": "errore", "errore": str(exc)}
            print(f"  ERRORE: {exc}")
        results[key]["minuti"] = round((time.time() - started) / 60, 1)
        report.write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"  {results[key]['esito']} in {results[key]['minuti']} min, VRAM {results[key].get('vram_max_mb')} MB")
    print(f"Rapporto: {report}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
