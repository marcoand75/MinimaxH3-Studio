"""Prove reali della durata estesa: avviale con l'app aperta. Usa la GPU e richiede ore.

    python tools/test_video_lunghi.py                      elenco delle prove e tempi stimati
    python tools/test_video_lunghi.py --dry-run all        solo il piano delle clip, senza generare
    python tools/test_video_lunghi.py --run A1,A2 --image C:\\foto\\a.png

Immagini e video: --image (B, C, F, M), --image2 (B), --video (F, M, almeno 12 secondi), --audio (M, facoltativo).
Rapporto in outputs/test_video_lunghi/. Il giudizio sulle giunzioni resta visivo e all'ascolto.
"""

import argparse
import json
import sys
import time
import uuid
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PROMPT = (
    "summary: a woman in a red coat walks through a city.\n"
    "detailed_description:\n"
    "[Shot 1] Live-action, medium shot, a woman in a red coat walks along a river at a steady pace.\n"
    "[Shot 2] At 00:08.000, she stops at a railing and looks at the water.\n"
    "[Shot 3] At 00:14.000, she turns and keeps walking towards a bridge.\n"
    "overall_soundscape: footsteps, soft city ambience."
)
# descrive chi deve comparire: con PROMPT, che parla della donna del video sorgente, lo scambio non avviene
SWAP_PROMPT = (
    "subject_definitions:\n"
    "<Video 1>: source video of a person walking outdoors.\n"
    "<Picture 1>: target character reference.\n"
    "<Subject 1>: the man in <Picture 1>, with his face, hair, beard, navy jacket and trousers, replacing the original "
    "person in <Video 1>.\n"
    "summary: [video editing + character replacement] The original person in <Video 1> becomes <Subject 1>, looking "
    "exactly as in <Picture 1>, keeping camera, motion, timing and setting.\n"
    "retention_analysis:\n"
    "<Video 1> (source video editing): fully_preserved camera, motion, timing and setting.\n"
    "<Picture 1> (appears in [Shot 1]): reference for face, hair and clothing.\n"
    "<Subject 1> (appears in [Shot 1]): fully_preserved.\n"
    "detailed_description:\n"
    "[Shot 1] From 00:00.000 <Subject 1> performs the same actions as the person in <Video 1>. In every frame, from the "
    "first to the last, the person in <Video 1> is this same character exactly as in <Picture 1>, with no trace of the "
    "original person. Only this character changes, and everything else stays as in <Video 1>.\n"
    "overall_soundscape: The source soundtrack continues throughout.\n"
    "non_diegetic_music: N/A"
)
SPEECH = "\nThe woman speaks: <d>I have walked this street many times. Today it looks different. Let us see where it goes.</d>"

# id: (descrizione, minuti stimati su 8 GB)
TESTS = {
    "A1": ("Solo testo, 20 s, metodo mask", 30),
    "A2": ("Solo testo, 20 s, metodo guide, stesso seed di A1 (confronto giunzioni)", 30),
    "B": ("FL2VA, prima e ultima immagine, 20 s", 30),
    "C": ("Ref2VA con dialogo, 20 s", 35),
    "D": ("Annullo dopo la prima clip, ripresa, poi rigenerazione dalla clip 2", 60),
    "E": ("Pass 2 (upscale + 48 fps) a pezzi sul risultato di C", 70),
    "F": ("Character Swap, 12 s in due clip", 40),
    "G": ("Durata lunga: 60 s solo testo (deriva di colore, volto, voce)", 100),
    "M": ("Ref2VA con video e audio di riferimento, 16 s", 40),
    "P": ("Prolunga: 12 s in piu' in coda a un video lungo gia' finito (A1 o --job)", 25),
    "S": ("Video lungo a scene: 3 scene, uno stacco e una continuazione, 24 s", 40),
}


def config():
    try:
        return json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


CFG = config().get("network") or {}
BASE = f"http://127.0.0.1:{CFG.get('port') or 8000}"


def call(method, path, body=None, raw=None, ctype="application/json"):
    data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
    req = urllib.request.Request(BASE + path, data=data, method=method, headers={"Content-Type": ctype})
    if CFG.get("api_key"):
        req.add_header("X-API-Key", CFG["api_key"])
    try:
        with urllib.request.urlopen(req, timeout=120) as res:
            return json.loads(res.read())
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"{method} {path}: HTTP {exc.code} {exc.read().decode(errors='replace')[:400]}")


ON_JOB = None      # chiamata con l'id di ogni lavoro creato (la usa prove_complete.py)
LIMIT = None       # ora (time.time) oltre la quale un lavoro va annullato
STOP = None        # funzione che dice se mettere in pausa adesso
RESUME = None      # lavoro in pausa da riprendere al posto di crearne uno nuovo


class Paused(Exception):
    """Prova messa in pausa: il lavoro e' annullato, le clip gia' fatte restano."""


def pause(job_id):
    call("DELETE", f"/api/v1/jobs/{job_id}")
    for _ in range(60):
        if call("GET", f"/api/v1/jobs/{job_id}")["status"] not in ("queued", "running", "upscaling"):
            break
        time.sleep(1)
    raise Paused(job_id)


def submit(body):
    global RESUME
    if RESUME:
        job_id, RESUME = RESUME, None
        print(f"  riprendo il job {job_id}", flush=True)
        call("POST", f"/api/v1/jobs/{job_id}/resume", {})
        return job_id
    job_id = call("POST", "/api/v1/generate", body)["job_id"]
    print(f"  job {job_id}", flush=True)
    if ON_JOB:
        ON_JOB(job_id)
    return job_id


def call_upload(path, route):
    mark = uuid.uuid4().hex
    head = (f'--{mark}\r\nContent-Disposition: form-data; name="file"; filename="source{path.suffix}"\r\n'
            "Content-Type: video/mp4\r\n\r\n").encode()
    raw = head + path.read_bytes() + f"\r\n--{mark}--\r\n".encode()
    return call("POST", route, raw=raw, ctype=f"multipart/form-data; boundary={mark}")


def upload_video(path, route="/api/v1/staging/video"):
    return call_upload(path, route)["filename"]


def request(test, args, dry=False):
    ov = {"quality_mode": "superdraft", "use_turbo_lora": True, "megapixels": 0.25, "seed": 1234,
          "aspect_ratio": "9:16 (Portrait Widescreen)", "arch_mode": "fl2va", "duration_mode": "extended",
          "extended": {"total_sec": 20, "method": "guide" if test == "A2" else "mask"}}
    images, prompt = [], PROMPT
    if test == "B":
        images = [args.image, args.image2]
    if test == "C":
        images, prompt, ov["arch_mode"] = [args.image], PROMPT + SPEECH, "ref2va"
    if test == "D":
        ov["extended"] = {"total_sec": 24, "method": "auto"}
    if test == "G":
        ov["extended"] = {"total_sec": 60, "method": "auto"}
    if test == "S":
        ov["extended"] = {"method": "auto", "scenes": [
            {"sec": 8, "action": "She walks along the river and slows down."},
            {"sec": 8, "action": "Inside a small cafe, she sits by the window and picks up a cup.",
             "speech": "I needed a break.", "transition": "cut"},
            {"sec": 8, "action": "She puts the cup down and smiles at someone outside.", "transition": "continue"}]}
    if test == "M":
        if not (args.image and args.video):
            if not dry:
                raise RuntimeError("servono --image e --video")
            return None
        route = "/api/v1/staging/media?kind="
        m3 = {"video_refs": [{"name": "video", "retention": "partially_preserved",
                              "file": "" if dry else upload_video(Path(args.video), route + "video")}], "audio_refs": []}
        if args.audio:
            m3["audio_refs"] = [{"name": "audio", "retention": "reference",
                                 "file": "" if dry else upload_video(Path(args.audio), route + "audio")}]
        images = [args.image]
        prompt = PROMPT + "\nThe movement follows <Video 1>."
        ov.update(arch_mode="ref2va", extended={"total_sec": 16, "method": "auto"}, modifiers={"m1": "none", "m3": m3})
    if test == "F":
        ov.update(arch_mode="char_swap", extended={"total_sec": 12, "method": "auto", "max_clip_frames": 192})
        if not args.video:
            if not dry:
                raise RuntimeError("serve --video")
            return None
        ov["source_video"] = upload_video(Path(args.video))
        images, prompt = [args.image], SWAP_PROMPT
    if not dry and any(not i for i in images):
        raise RuntimeError("serve --image (e --image2 per la prova B)")
    refs = [{"local_path": str(Path(i).resolve())} for i in images if i]
    return {"prompt": prompt, "ref_images": refs, "overrides": ov}


def wait(job_id, stop_after_first=False):
    last, silent = "", 0
    while True:
        try:
            job, silent = call("GET", f"/api/v1/jobs/{job_id}"), 0
        except OSError as exc:       # app occupata o in riavvio: riprova per 5 minuti
            silent += 1
            if silent > 30:
                raise RuntimeError(f"l'app non risponde più: {exc}")
            time.sleep(10)
            continue
        if LIMIT and time.time() > LIMIT:
            call("DELETE", f"/api/v1/jobs/{job_id}")
            raise RuntimeError("tempo massimo superato, lavoro annullato")
        chain = job.get("chain") or {}
        line = f"{job['status']} clip {chain.get('done', '-')}/{chain.get('count', '-')} {job.get('node_label') or ''}"
        if line != last:
            print(f"  {time.strftime('%H:%M:%S')} {line}", flush=True)
            last = line
        if stop_after_first and (chain.get("done") or 0) >= 1 and job["status"] == "running":
            call("DELETE", f"/api/v1/jobs/{job_id}")
            stop_after_first = False
        if STOP and job["status"] in ("queued", "running", "upscaling") and STOP():
            pause(job_id)
        busy = job["status"] in ("queued", "running", "upscaling") or job.get("postprocess_status") in ("pending", "running")
        if not busy:
            return job
        time.sleep(10)


def finish(job_id, expect="completed", **kw):
    job = wait(job_id, **kw)
    if job["status"] != expect:
        raise RuntimeError(f"stato {job['status']} invece di {expect}: {job.get('error')}")
    return job


def run(test, args, done):
    if test == "E":
        job_id = done.get("C", {}).get("job_id") or args.job
        if not job_id:
            raise RuntimeError("esegui prima C, oppure indica --job <id>")
        call("POST", f"/api/v1/jobs/{job_id}/postprocess", {"upscale_mode": "fast_2x", "rife_mode": "2x_48fps"})
        job = finish(job_id)
        if job.get("postprocess_status") != "completed":
            raise RuntimeError(f"Pass 2 fallito: {job.get('postprocess_error')}")
        return {"job_id": job_id}
    if test == "P":
        job_id = done.get("A1", {}).get("job_id") or args.job
        if not job_id:
            raise RuntimeError("esegui prima A1, oppure indica --job <id>")
        call("POST", f"/api/v1/jobs/{job_id}/extended/extend",
             {"add_sec": 12, "action": "She reaches the bridge and stops to look at the sunset."})
        finish(job_id)
        return report(job_id)
    job_id = submit(request(test, args))
    if test == "D":
        finish(job_id, expect="cancelled", stop_after_first=True)
        call("POST", f"/api/v1/jobs/{job_id}/resume", {})
        finish(job_id)
        call("POST", f"/api/v1/jobs/{job_id}/resume", {"from_clip": 2})
    finish(job_id)
    return report(job_id)


def report(job_id):
    view = call("GET", f"/api/v1/jobs/{job_id}/extended")
    return {"job_id": job_id, "clips": view["count"], "total_sec": view["total_sec"], "method": view["method"],
            "clip_seconds": [c["seconds"] for c in view["clips"]], "revisions": [c["revision"] for c in view["clips"]],
            "seams": (view.get("final") or {}).get("seams")}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--run")
    ap.add_argument("--dry-run", dest="dry")
    ap.add_argument("--image")
    ap.add_argument("--image2")
    ap.add_argument("--video")
    ap.add_argument("--audio")
    ap.add_argument("--job")
    args = ap.parse_args()
    wanted = args.run or args.dry
    if not wanted:
        print(__doc__)
        for key, (text, minutes) in TESTS.items():
            print(f"  {key:3} ~{minutes:3} min  {text}")
        total = sum(m for _, m in TESTS.values())
        print(f"  Totale ~{total / 60:.1f} ore (stima, puo' variare anche del 50%)")
        return 0
    ids = list(TESTS) if wanted == "all" else [t.strip().upper() for t in wanted.split(",")]
    unknown = [t for t in ids if t not in TESTS]
    if unknown:
        ap.error(f"prove sconosciute: {unknown}")
    out = ROOT / "outputs" / "test_video_lunghi"
    out.mkdir(parents=True, exist_ok=True)
    results, failed = {}, 0
    for test in ids:
        print(f"== {test}: {TESTS[test][0]}")
        started = time.time()
        try:
            if args.dry:
                if test in ("E", "P"):
                    continue
                body = request(test, args, dry=True)
                if body is None:
                    print("  saltata: serve --video (e --image per la prova M)")
                    continue
                plan = call("POST", "/api/v1/extended/plan", {"prompt": body["prompt"], "overrides": body["overrides"]})
                print(f"  {len(plan['clips'])} clip {[c['frames'] for c in plan['clips']]} frame, {plan['total_sec']} s")
                continue
            results[test] = {"esito": "ok", **run(test, args, results)}
        except Exception as exc:
            failed += 1
            results[test] = {"esito": "errore", "errore": str(exc)}
            print(f"  ERRORE: {exc}")
        results.get(test, {})["minuti"] = round((time.time() - started) / 60, 1)
        if not args.dry:
            report = out / f"report_{time.strftime('%Y%m%d')}_{'_'.join(ids)}.json"
            report.write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")
            print(f"  {results[test]['esito']} in {results[test]['minuti']} min -> {report}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
