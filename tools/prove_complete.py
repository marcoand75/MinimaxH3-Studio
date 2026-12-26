"""Tutte le prove reali del progetto, in una o più sessioni. In tutto usano la GPU per circa 11 ore.

Su Windows basta un doppio clic su prove.bat, nella cartella del progetto. Gli stessi comandi a mano:

    runtime\\venv\\Scripts\\python tools\\prove_complete.py --controlla      verifica che sia tutto pronto, senza usare la GPU
    runtime\\venv\\Scripts\\python tools\\prove_complete.py --run all        tutte le prove; rilanciato, rifà solo quelle non riuscite
    runtime\\venv\\Scripts\\python tools\\prove_complete.py --run all --ore 2   si mette in pausa da solo dopo 2 ore
    runtime\\venv\\Scripts\\python tools\\prove_complete.py --ferma          pausa subito (da un'altra finestra; va bene anche Ctrl+C)
    runtime\\venv\\Scripts\\python tools\\prove_complete.py --ferma dopo     pausa alla fine della prova in corso
    runtime\\venv\\Scripts\\python tools\\prove_complete.py --stato          cosa è fatto e cosa manca
    runtime\\venv\\Scripts\\python tools\\prove_complete.py --run P,S        solo alcune, anche se già riuscite
    runtime\\venv\\Scripts\\python tools\\prove_complete.py --pulisci        toglie dallo Storico i lavori di prova rimasti

Le prove riuscite non si ripetono. Un video lungo in pausa riprende dalle clip già fatte; le prove brevi, D ed E ricominciano.
In pausa la memoria della GPU viene liberata.
Non serve nessun file: le prime due prove creano le immagini, il video e la voce usati dalle altre.
I lavori di prova vengono tolti dallo Storico appena non servono più; i video restano in outputs/.
Rapporto, dati dei lavori e fogli di fotogrammi da guardare sono in outputs/prove_complete/.
Va lanciato con il Python dell'app (serve PyAV). Opzioni: --porta, --da-capo.
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_componenti_facoltativi as addons  # noqa: E402
import test_video_lunghi as long  # noqa: E402

OUT = long.ROOT / "outputs" / "prove_complete"
STATE = OUT / "stato.json"
STOP_FILE = OUT / "ferma.txt"
FILES = {"image": OUT / "donna_1.png", "image2": OUT / "donna_2.png", "man": OUT / "uomo_1.png", "man2": OUT / "uomo_2.png",
         "voice": OUT / "voce.wav"}
MAN = (
    "summary: a man in a blue jacket talks to the camera.\ndetailed_description:\n"
    "[Shot 1] Live-action, medium shot, a man in a blue jacket stands in a park, faces the camera and moves his hands while he talks.\n"
    "overall_soundscape: quiet park ambience.\nThe man speaks: <d>Good morning. Today we are going for a long walk.</d>"
)
BASE = {"quality_mode": "superdraft", "use_turbo_lora": True, "megapixels": 0.25, "seed": 1234,
        "aspect_ratio": "9:16 (Portrait Widescreen)", "arch_mode": "fl2va", "duration_mode": "preset", "duration_sec": 5.0}

# id: (descrizione, minuti stimati su 8 GB, prove da cui dipende), nell'ordine in cui vengono eseguite
TESTS = {
    "R0": ("Video normale di 5 s solo testo, con voce", 10, ()),
    "A1": (long.TESTS["A1"][0], 30, ()),
    "N1": ("Controlli rapidi: errori previsti, messaggi in inglese, divisione in scene con AI", 1, ("R0",)),
    "R1": ("Ref2VA con primo e ultimo fotogramma, video e audio di riferimento, 5 s", 15, ("R0", "A1")),
    "R2": ("Character Swap, 2 foto a 736 px, durata originale del video", 40, ("R0", "A1")),
    "R3": ("Post-processing a 60 fps", 10, ("R0",)),
    "N2": ("Annullo del Pass 2: la coda deve ripartire", 10, ("R0",)),
    "A2": (long.TESTS["A2"][0], 30, ()),
    "B": (long.TESTS["B"][0], 30, ("A1",)),
    "C": (long.TESTS["C"][0], 35, ("A1",)),
    "P": ("Prolunga: 12 s in più in coda ad A1, in continuità", 25, ("A1",)),
    "P2": ("Prolunga una seconda volta, con stacco e battuta", 25, ("P",)),
    "S": (long.TESTS["S"][0], 40, ()),
    "M": (long.TESTS["M"][0], 40, ("R0", "A1")),
    "E": (long.TESTS["E"][0], 70, ("C",)),
    "F": (long.TESTS["F"][0], 40, ("R0", "A1")),
    "D": (long.TESTS["D"][0], 60, ()),
    "T1": (addons.TESTS["T1"][0], 10, ()),
    "T2": (addons.TESTS["T2"][0], 10, ()),
    "T3": (addons.TESTS["T3"][0], 10, ("A1",)),
    "T4": (addons.TESTS["T4"][0], 10, ("A1",)),
    "G": (long.TESTS["G"][0], 100, ()),
}
RESUMABLE = {"A1", "A2", "B", "C", "P", "P2", "S", "M", "F", "G"}      # video lunghi: ripartono dalle clip già fatte
SAME_JOB = {"P": "A1", "P2": "A1", "E": "C", "R3": "R0", "N2": "R0"}   # lavorano sul job di un'altra prova


class State:
    """Esiti e lavori creati, salvati a ogni passo: dopo un'interruzione si riparte da qui."""

    def __init__(self, fresh=False):
        empty = {"prove": {}, "serie": [], "lista": None, "prima": None}
        self.data = {**empty, "lavori": {}}
        if STATE.is_file():
            self.data.update(json.loads(STATE.read_text(encoding="utf-8")))
        if fresh:
            self.data.update(empty)      # i lavori restano da togliere dallo Storico

    def save(self):
        OUT.mkdir(parents=True, exist_ok=True)
        tmp = STATE.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, indent=2, ensure_ascii=False), encoding="utf-8")
        tmp.replace(STATE)

    def ok(self, test):
        return (self.data["prove"].get(test) or {}).get("esito") == "ok"

    def job(self, test):
        job_id = (self.data["prove"].get(test) or {}).get("job_id")
        if not job_id:
            raise RuntimeError(f"manca il lavoro della prova {test}")
        return job_id


# ------------------------------------------------------------- lettura dei video

def read_media(path, small=48):
    """Durate, fotogrammi rimpiccioliti e audio mono di un file."""
    import av
    import numpy as np

    frames, sound, rate = [], [], 0
    with av.open(str(path)) as box:
        video = box.streams.video[0]
        fps = float(video.average_rate)
        for frame in box.decode(video):
            frames.append(frame.reformat(width=small, height=small, format="rgb24").to_ndarray())
    with av.open(str(path)) as box:
        if box.streams.audio:
            rate = box.streams.audio[0].rate
            mono = av.AudioResampler(format="flt", layout="mono", rate=rate)
            for frame in box.decode(audio=0):
                sound += [f.to_ndarray().ravel() for f in mono.resample(frame)]
            sound += [f.to_ndarray().ravel() for f in mono.resample(None)]
    audio = np.concatenate(sound) if sound else np.zeros(0, "float32")
    return {"fps": fps, "frames": np.stack(frames), "audio": audio, "rate": rate}


def save_frames(path, wanted):
    """Salva a piena risoluzione i fotogrammi scelti: {indice: file} (-1 = ultimo)."""
    import av

    with av.open(str(path)) as box:
        last = None
        for i, frame in enumerate(box.decode(video=0)):
            last = frame
            if i in wanted:
                frame.to_image().save(wanted[i])
    if -1 in wanted:
        last.to_image().save(wanted[-1])


def save_voice(path, dst):
    import wave

    import numpy as np

    media = read_media(path, 16)
    with wave.open(str(dst), "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(media["rate"])
        out.writeframes((np.clip(media["audio"], -1, 1) * 32767).astype("<i2").tobytes())


def sheet(path, dst, rows, width=150):
    """Foglio di fotogrammi: una riga per ogni elenco di indici."""
    import av
    from PIL import Image

    need, found = {i for row in rows for i in row}, {}
    with av.open(str(path)) as box:
        for i, frame in enumerate(box.decode(video=0)):
            if i in need:
                found[i] = frame.to_image().resize((width, round(width * frame.height / frame.width)))
    if not found:
        return
    height = next(iter(found.values())).height
    page = Image.new("RGB", (width * max(map(len, rows)), (height + 6) * len(rows)))
    for y, row in enumerate(rows):
        for x, i in enumerate(row):
            if i in found:
                page.paste(found[i], (x * width, y * (height + 6)))
    page.save(dst, quality=88)


def inspect(path, seconds=None, fps=24, seams=(), tag=""):
    """Controlli automatici su un video finito. Ritorna (misure, avvisi); un difetto certo solleva RuntimeError."""
    import numpy as np

    media = read_media(path)
    frames, audio, rate = media["frames"].astype("float32"), media["audio"], media["rate"]
    length = len(frames) / media["fps"]
    spoken = len(audio) / rate if rate else 0.0
    bad, warn = [], []
    if abs(media["fps"] - fps) > 0.1:
        bad.append(f"{media['fps']:.2f} fps invece di {fps}")
    if seconds and abs(length - seconds) > 0.3:
        bad.append(f"dura {length:.2f} s invece di {seconds:.2f}")
    if not len(audio):
        bad.append("manca l'audio")
    elif abs(spoken - length) > 0.25:
        bad.append(f"audio {spoken:.2f} s, video {length:.2f} s")
    flat = (frames.std(axis=(1, 2, 3)) < 3).mean()
    if flat > 0.2:
        bad.append(f"{flat:.0%} dei fotogrammi è di un solo colore")
    if len(audio) and float(np.sqrt((audio ** 2).mean())) < 1e-4:
        warn.append("audio muto")
    still = run_length = 0
    for value in np.abs(np.diff(frames, axis=0)).mean(axis=(1, 2, 3)):
        run_length = run_length + 1 if value < 0.02 else 0
        still = max(still, run_length)
    if still > 2 * media["fps"]:
        warn.append(f"immagine ferma per {still / media['fps']:.1f} s")
    for seam in seams or ():
        where = f"giunzione a {seam.get('at_sec')} s"
        for key, limit in (("join_ratio", 3.0), ("new_content_ratio", 4.0)):
            # senza new_content_ratio e' uno stacco: il salto e' voluto
            if "new_content_ratio" in seam and (seam.get(key) or 0) > limit:
                warn.append(f"{where}: salto {seam[key]} volte il movimento normale")
        if len(audio) and seam.get("at_sec"):
            at, near = int(seam["at_sec"] * rate), int(0.02 * rate)
            step = np.abs(np.diff(audio))
            usual = float(np.percentile(step, 99.9))
            if usual > 0 and at + near < len(step) and float(step[max(0, at - near):at + near].max()) > 3 * usual:
                warn.append(f"{where}: possibile scatto nell'audio")
    drift = [round(float(x), 1) for x in (frames[-12:].mean(axis=(0, 1, 2)) - frames[:12].mean(axis=(0, 1, 2)))]
    if tag:
        n = len(frames)
        rows = [[round(i * (n - 1) / 11) for i in range(12)]]
        rows += [[int(s["at_sec"] * fps) + d for d in range(-6, 6)] for s in seams or () if s.get("at_sec")]
        sheet(path, OUT / f"{tag}.jpg", rows)
    measures = {"file": str(path), "secondi": round(length, 3), "secondi_audio": round(spoken, 3), "fps": round(media["fps"], 3),
                "deriva_rgb": drift}
    if bad:
        raise RuntimeError("; ".join(bad) + f" ({path})")
    return measures, warn


# ------------------------------------------------------------- prove

def job_of(job_id):
    return long.call("GET", f"/api/v1/jobs/{job_id}")


def checked(test, job_id, seconds=None, fps=24, seams=(), field="output_video_path", **extra):
    job = job_of(job_id)
    path = Path(job[field])
    if test in SAME_JOB:       # la prova successiva sullo stesso lavoro riscrive questo file
        path = Path(shutil.copyfile(path, OUT / f"{test}.mp4"))
    measures, warn = inspect(path, seconds, fps, seams, test)
    if job.get("note"):
        warn.append(str(job["note"]))
    return {"job_id": job_id, **extra, **measures, "avvisi": warn}


def checked_long(test, job_id, **extra):
    info = long.report(job_id)
    return checked(test, job_id, info["total_sec"], seams=info["seams"], clip=info["clips"], metodo=info["method"],
                   secondi_per_clip=info["clip_seconds"], revisioni=info["revisions"], giunzioni=info["seams"], **extra)


def generate(prompt, images, overrides):
    refs = [{"local_path": str(p)} for p in images]
    job_id = long.submit({"prompt": prompt, "ref_images": refs, "overrides": overrides})
    long.finish(job_id)
    return job_id


def refused(path, body, code):
    try:
        long.call("POST", path, body)
    except RuntimeError as exc:
        if f"HTTP {code}" in str(exc):
            return
        raise
    raise RuntimeError(f"{path}: accettato, doveva rispondere {code}")


def clips(job_id):
    return long.call("GET", f"/api/v1/jobs/{job_id}/extended")


def run_r0(state):
    job_id = generate(MAN, [], BASE)
    result = checked("R0", job_id, 5.0)
    save_frames(result["file"], {0: FILES["man"], 60: FILES["man2"]})
    save_voice(result["file"], FILES["voice"])
    return result


def run_a1(state):
    job_id = long.submit(long.request("A1", SimpleNamespace(image=None, image2=None, video=None, audio=None)))
    long.finish(job_id)
    result = checked_long("A1", job_id)
    save_frames(result["file"], {0: FILES["image"], 96: FILES["image2"]})
    # copia: Prolunga riscrive il finale di questo lavoro
    shutil.copyfile(result["file"], OUT / "donna.mp4")
    return result


def run_n1(state):
    job_id, done, warn = state.job("R0"), [], []
    refused(f"/api/v1/jobs/{job_id}/extended/extend", {"add_sec": 5}, 400)
    done.append("un video normale non si può prolungare")
    refused("/api/v1/extended/plan", {"prompt": "x", "overrides": {"extended": {"scenes": [{"sec": -1}]}}}, 400)
    done.append("scena con durata non valida rifiutata")
    if len(long.call("GET", "/api/v1/i18n/messages")) < 50:
        raise RuntimeError("tabella dei messaggi in inglese incompleta")
    done.append("messaggi in inglese")
    if (long.call("GET", "/api/v1/config").get("ai") or {}).get("aimode"):
        try:
            scenes = long.call("POST", "/api/v1/ai/split-scenes", {
                "story": "A woman leaves home in the rain, reaches a small cafe and meets an old friend.", "total_sec": 30})["scenes"]
            plan = long.call("POST", "/api/v1/extended/plan", {"prompt": long.PROMPT, "overrides": {"extended": {"scenes": scenes}}})
            done.append(f"AI: {len(scenes)} scene, {plan['total_sec']} s")
        except (RuntimeError, OSError) as exc:
            warn.append(f"divisione in scene con AI non riuscita: {exc}")     # dipende da un servizio esterno
    else:
        warn.append("AI non attiva: divisione in scene non provata")
    return {"controlli": done, "avvisi": warn}


def run_r1(state):
    video = OUT / "uomo.mp4"
    shutil.copyfile(job_of(state.job("R0"))["output_video_path"], video)
    route = "/api/v1/staging/media?kind="
    m3 = {"video_refs": [{"name": "video", "retention": "partially_preserved", "file": long.upload_video(video, route + "video")}],
          "audio_refs": [{"name": "audio", "retention": "reference", "file": long.upload_video(FILES["voice"], route + "audio")}]}
    prompt = long.PROMPT + "\nThe hand gestures follow <Video 1>. The voice follows <Audio 1>." + long.SPEECH
    job_id = generate(prompt, [FILES["image"], FILES["image2"]],
                      {**BASE, "arch_mode": "ref2va", "modifiers": {"m1": "first_and_last", "m3": m3}})
    return checked("R1", job_id, 5.0)


def run_r2(state):
    source = Path(job_of(state.job("R0"))["output_video_path"])
    info = long.call_upload(source, "/api/v1/staging/video")
    job_id = generate("", [FILES["image"], FILES["image2"]], {
        "arch_mode": "char_swap", "source_video": info["filename"], "short_edge": 736, "duration_mode": "source",
        "video_frames_24fps": info["frames_at_24fps"], "seed": 1234})
    return checked("R2", job_id, info["recommended_frames"] / 24)


def run_r3(state):
    job_id = state.job("R0")
    before = read_media(job_of(job_id)["output_video_path"], 16)
    long.call("POST", f"/api/v1/jobs/{job_id}/postprocess", {"upscale_mode": "none", "rife_mode": "60fps"})
    job = long.finish(job_id)
    if job.get("postprocess_status") != "completed":
        raise RuntimeError(f"Pass 2 fallito: {job.get('postprocess_error')}")
    return checked("R3", job_id, len(before["frames"]) / before["fps"], 60, field="postprocessed_video_path")


def run_n2(state):
    job_id = state.job("R0")
    body = {"upscale_mode": "fast_2x", "rife_mode": "2x_48fps"}
    seconds = len(read_media(job_of(job_id)["output_video_path"], 16)["frames"]) / 24
    long.call("POST", f"/api/v1/jobs/{job_id}/postprocess", body)
    limit = time.time() + 300
    while (job := job_of(job_id)).get("postprocess_status") != "running":
        # annullare un lavoro gia' concluso lo toglierebbe dallo Storico
        if job.get("postprocess_status") == "failed" or time.time() > limit:
            raise RuntimeError(f"il Pass 2 non parte: {job.get('postprocess_error')}")
        time.sleep(0.5)
    long.call("DELETE", f"/api/v1/jobs/{job_id}")
    job = long.finish(job_id)
    if job.get("postprocess_status") == "completed":
        raise RuntimeError("il Pass 2 è finito prima dell'annullo")
    time.sleep(5)
    long.call("POST", f"/api/v1/jobs/{job_id}/postprocess", body)
    job = long.finish(job_id)
    if job.get("postprocess_status") != "completed":
        raise RuntimeError(f"dopo l'annullo il Pass 2 non riparte: {job.get('postprocess_error')}")
    return checked("N2", job_id, seconds, 48, field="postprocessed_video_path")


def run_extend(state, test, body):
    job_id = state.job("A1")
    if long.RESUME:
        before = state.data["prima"]
        long.submit(None)
    else:
        before = state.data["prima"] = clips(job_id)
        state.save()
        long.call("POST", f"/api/v1/jobs/{job_id}/extended/extend", body)
    long.finish(job_id)
    after = clips(job_id)
    old = before["count"]
    if after["count"] <= old or after["total_sec"] < before["total_sec"] + body["add_sec"] - 1.5:
        raise RuntimeError(f"da {before['total_sec']} a {after['total_sec']} s: non si è allungato")
    if [(c["seed"], c["revision"]) for c in after["clips"][:old]] != [(c["seed"], c["revision"]) for c in before["clips"]]:
        raise RuntimeError("le clip già fatte sono state rigenerate")
    return checked_long(test, job_id, secondi_prima=before["total_sec"])


def run_long(state, test):
    args = SimpleNamespace(image=str(FILES["image"]), image2=str(FILES["image2"]), video=None, audio=None, job=None)
    if test == "F":
        args.image, args.video = str(FILES["man"]), str(OUT / "donna.mp4")
    if test == "M":
        args.video, args.audio = str(OUT / "uomo.mp4"), str(FILES["voice"])
        shutil.copyfile(job_of(state.job("R0"))["output_video_path"], args.video)
    done = {"C": {"job_id": state.job("C")}} if test == "E" else {}
    job_id = long.run(test, args, done)["job_id"]
    if test == "E":
        return checked("E", job_id, clips(job_id)["total_sec"], 48, field="postprocessed_video_path")
    result = checked_long(test, job_id)
    if test == "D" and (result["revisioni"][0] != 1 or result["revisioni"][1] < 2):
        raise RuntimeError(f"revisioni delle clip inattese: {result['revisioni']}")
    return result


def run_addon(test):
    result = addons.run(test, SimpleNamespace(image=str(FILES["image"]), mp=0.4))
    if test in ("T2", "T4") and "anyflow" not in str(result["lora"]).lower():
        raise RuntimeError(f"AnyFlow non usato: {result['avvisi']}")
    return checked(test, result["job_id"], 5.0, lora=result["lora"])


def execute(state, test):
    single = {"R0": run_r0, "A1": run_a1, "N1": run_n1, "R1": run_r1, "R2": run_r2, "R3": run_r3, "N2": run_n2}
    if test in single:
        return single[test](state)
    if test == "P":
        return run_extend(state, test, {"add_sec": 12, "action": "She reaches the bridge and stops to look at the sunset."})
    if test == "P2":
        return run_extend(state, test, {"add_sec": 8, "action": "Inside a small cafe, she sits by the window.",
                                        "speech": "I needed a break.", "transition": "cut"})
    return run_addon(test) if test.startswith("T") else run_long(state, test)


# ------------------------------------------------------------- Storico

def exists(job_id):
    try:
        job_of(job_id)
        return True
    except RuntimeError as exc:
        if "HTTP 404" in str(exc):
            return False
        raise


def forget(state, job_id):
    """Toglie il lavoro dallo Storico, dopo averne salvato i dati. I file in outputs/ restano."""
    if exists(job_id):
        job = job_of(job_id)
        (OUT / "lavori").mkdir(parents=True, exist_ok=True)
        (OUT / "lavori" / f"{state.data['lavori'][job_id]}_{job_id}.json").write_text(
            json.dumps(job, indent=2, ensure_ascii=False), encoding="utf-8")
        for _ in range(60):
            if long.call("DELETE", f"/api/v1/jobs/{job_id}").get("deleted"):      # se è attivo prima lo annulla
                break
            time.sleep(2)
        else:
            raise RuntimeError(f"il lavoro {job_id} non si ferma")
    state.data["lavori"].pop(job_id)
    state.save()


def clean(state, todo=None):
    """Toglie i lavori che nessuna prova ancora da fare userà."""
    todo = {*todo, *(t for t in state.data["serie"] if not state.ok(t))} if todo is not None else ()
    needed = {state.data["prove"].get(d, {}).get("job_id") for t in todo for d in TESTS[t][2]}
    needed |= {r.get("job_id") for t, r in state.data["prove"].items() if t in todo and r["esito"] == "in pausa"}
    for job_id in list(state.data["lavori"]):
        if job_id not in needed:
            forget(state, job_id)


def with_bases(state, wanted, redo):
    """Aggiunge le prove da cui dipendono quelle richieste, se il loro lavoro non c'è più."""
    todo, again = set(), set()

    def add(test):
        if test in todo:
            return
        todo.add(test)
        for dep in TESTS[test][2]:
            row = state.data["prove"].get(dep) or {}
            if not state.ok(dep) or not row.get("job_id") or not exists(row["job_id"]) or dep in again:
                again.add(dep)
                add(dep)

    for test in wanted:
        if redo or not state.ok(test):
            add(test)
    if "A1" in todo and "P2" in todo:
        todo.add("P")
    return [t for t in TESTS if t in todo]


# ------------------------------------------------------------- comandi

def connect(port, open_app=False):
    last = long.ROOT / "runtime" / "last_port.txt"
    for attempt in range(120):
        ports = [port] if port else [long.CFG.get("port") or 8000]
        if not port and last.is_file():
            ports.append(last.read_text().strip())
        for p in ports:
            long.BASE = f"http://127.0.0.1:{p}"
            try:
                with urllib.request.urlopen(long.BASE + "/health", timeout=5):
                    return
            except OSError:
                continue
        launcher = long.ROOT / "MiniMaxH3Studio.vbs"
        if not open_app or port or os.name != "nt" or not launcher.is_file():
            break
        if attempt == 0:
            print("Apro MiniMax H3 Studio...", flush=True)
            subprocess.Popen(["wscript.exe", str(launcher)], cwd=long.ROOT)
        time.sleep(2)
    raise SystemExit(f"L'app non risponde (porte provate: {ports}). Aprila e riprova.")


def wait_engine():
    """All'apertura dell'app il motore impiega qualche minuto."""
    for attempt in range(120):
        status = long.call("GET", "/api/v1/engine/status")["engine_status"]
        if status == "ready":
            return
        if status in ("stopped", "error", "offline") and attempt in (6, 60):
            try:
                long.call("POST", "/api/v1/engine/start", {})
            except (RuntimeError, OSError):
                pass                       # l'avvio può durare più dell'attesa della risposta
        if attempt == 0:
            print("Aspetto il motore...", flush=True)
        time.sleep(5)


def free_gpu():
    try:
        long.call("POST", "/api/v1/models/unload", {})
    except (RuntimeError, OSError):
        pass


def pace(state):
    """Quanto le prove riuscite sono durate rispetto alla stima."""
    done = [(r["minuti"], TESTS[t][1]) for t, r in state.data["prove"].items() if r["esito"] == "ok" and TESTS[t][1] >= 10]
    return sum(d[0] for d in done) / sum(d[1] for d in done) if done else 1.0


def show(state):
    left = 0
    for test, (text, minutes, _) in TESTS.items():
        row = state.data["prove"].get(test) or {}
        outcome = row.get("esito") or "da fare"
        if outcome != "ok":
            left += minutes
        spent = f"{row['minuti']} min" if outcome == "ok" else f"~{minutes * pace(state):.0f} min"
        print(f"  {test:3} {outcome:12} {spent:>10}  {text}")
        if row.get("errore"):
            print(f"      {row['errore']}")
    done = sum(state.ok(t) for t in TESTS)
    print(f"Riuscite {done} su {len(TESTS)}. Mancano circa {left * pace(state) / 60:.1f} ore.")


def ready(ids):
    """Controlli prima di cominciare. Non usa la GPU. Senza AnyFlow si toglie da ids solo ciò che lo richiede."""
    problems = []

    def check(name, test):
        try:
            detail = test()
        except Exception as exc:
            problems.append(name)
            detail = f"PROBLEMA: {exc}"
        print(f"  {name}: {detail}")

    def libraries():
        import av
        import numpy  # noqa: F401
        import PIL  # noqa: F401
        return f"PyAV {av.__version__}"

    def new_code():
        try:
            long.call("GET", "/api/v1/i18n/messages")
        except RuntimeError:
            raise RuntimeError("l'app aperta è la versione vecchia: chiudila e riaprila")
        return "aggiornata"

    def engine():
        status = long.call("GET", "/api/v1/engine/status")["engine_status"]
        if status != "ready":
            raise RuntimeError(f"stato {status}")
        return "pronto"

    def queue():
        busy = [j["job_id"] for s in ("queued", "running", "upscaling") for j in long.call("GET", f"/api/v1/jobs?status={s}")["jobs"]]
        if busy:
            raise RuntimeError(f"{len(busy)} lavori attivi")
        return "vuota"

    def anyflow():
        addon = next(a for a in long.call("GET", "/api/v1/catalog")["optional_addons"] if "anyflow" in a["id"])
        if not addon["installed"]:
            ids[:] = [t for t in ids if t not in ("T2", "T4")]
            return "non installato (Configurazione, Componenti facoltativi): le prove T2 e T4 vengono saltate"
        return "installato"

    def disk():
        free = shutil.disk_usage(long.ROOT).free / 1e9
        if free < 8:
            raise RuntimeError(f"solo {free:.0f} GB liberi, ne servono almeno 8")
        return f"{free:.0f} GB liberi"

    def plans():
        none = SimpleNamespace(image=None, image2=None, video=None, audio=None)
        parts = []
        for test in ("A1", "D", "G", "S"):
            body = long.request(test, none, dry=True)
            plan = long.call("POST", "/api/v1/extended/plan", {"prompt": body["prompt"], "overrides": body["overrides"]})
            parts.append(f"{test} {len(plan['clips'])} clip")
        return ", ".join(parts)

    for name, test in (("Librerie", libraries), ("App", new_code), ("Motore", engine), ("Coda", queue),
                       ("AnyFlow 2.0", anyflow), ("Disco", disk), ("Piano delle clip", plans)):
        check(name, test)
    return problems


def lock():
    """Una sola esecuzione alla volta. Il blocco cade da solo se il programma si chiude."""
    OUT.mkdir(parents=True, exist_ok=True)
    handle = open(OUT / "in_corso.lock", "a+")
    try:
        handle.seek(0)
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        raise SystemExit("Le prove sono già in corso in un'altra finestra.")
    if os.name == "nt":
        import ctypes
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000001)      # il PC non va in sospensione durante le prove
    return handle


def stop_leftovers(state):
    """Se la finestra è stata chiusa durante una prova, il suo lavoro gira ancora nell'app: va in pausa e poi riprende."""
    for job_id in state.data["lavori"]:
        if exists(job_id) and job_of(job_id)["status"] in ("queued", "running", "upscaling"):
            try:
                long.pause(job_id)
            except long.Paused:
                pass


def interrupted(job_id, exc):
    """L'errore viene da un annullo fatto nell'app, o dall'app chiusa: si riprende più tardi."""
    if "tempo massimo" in str(exc):
        return False
    if isinstance(exc, OSError) or "non risponde" in str(exc):
        return True
    return bool(job_id) and str(exc).startswith(("stato cancelled", "stato interrupted"))


def stop_wanted():
    return STOP_FILE.read_text(encoding="utf-8").strip() if STOP_FILE.is_file() else ""


def resumable(state, test, row):
    """Il lavoro in pausa di questa prova, se ha già delle clip pronte."""
    job_id = row.get("job_id")
    if row.get("esito") != "in pausa" or test not in RESUMABLE or not job_id or not exists(job_id):
        return None
    if test in SAME_JOB and job_id != state.job(SAME_JOB[test]):
        return None          # nel frattempo la prova di base è stata rifatta
    if job_of(job_id)["status"] == "completed":
        return None
    try:
        return job_id if clips(job_id)["count"] else None
    except RuntimeError:
        return None          # fermato prima di cominciare


def run_all(state, ids, hours=None):
    """Ritorna (prove non riuscite, True se in pausa)."""
    failed, paused = [], False
    end = time.time() + hours * 3600 if hours else None
    for n, test in enumerate(ids):
        text, minutes, deps = TESTS[test]
        if stop_wanted() or (end and time.time() >= end):
            paused = True
            break
        if end and test not in RESUMABLE and time.time() + minutes * pace(state) * 60 > end:
            print(f"== {test}: rimandata, non sta nel tempo rimasto", flush=True)
            paused = True
            continue
        print(f"== {test} ({n + 1}/{len(ids)}, ~{minutes} min): {text}", flush=True)
        started, row = time.time(), None
        missing = [d for d in deps if d in failed or not state.ok(d)]
        if missing and paused:
            continue              # la prova di base è solo rimandata
        before = state.data["prove"].pop(test, None) or {}
        started_row = {"esito": "in pausa", "minuti": before.get("minuti") or 0 if before.get("esito") == "in pausa" else 0}
        current = {"job_id": SAME_JOB.get(test) and state.data["prove"].get(SAME_JOB[test], {}).get("job_id")}

        def created(job_id, test=test, current=current, started_row=started_row):
            current["job_id"] = started_row["job_id"] = job_id
            state.data["lavori"][job_id] = test
            state.save()

        if current["job_id"]:
            started_row["job_id"] = current["job_id"]
        long.ON_JOB = created
        long.LIMIT = started + max(30, minutes * 4) * 60
        long.STOP = lambda: stop_wanted() == "subito" or (end and time.time() >= end)
        long.RESUME = None if missing else resumable(state, test, before)
        if long.RESUME:
            current["job_id"] = started_row["job_id"] = long.RESUME
        state.data["prove"][test] = started_row        # se tutto si chiude di colpo, risulta già in pausa
        state.save()
        if missing:
            row = {"esito": "non eseguita", "errore": f"dipende da {', '.join(missing)}"}
        else:
            try:
                with addons.PeakVram() as vram:
                    row = {"esito": "ok", **execute(state, test)}
                row["vram_max_mb"] = vram.peak
            except (long.Paused, KeyboardInterrupt) as exc:
                if isinstance(exc, KeyboardInterrupt) and current["job_id"]:
                    try:
                        if job_of(current["job_id"])["status"] in ("queued", "running", "upscaling"):
                            long.pause(current["job_id"])
                    except (long.Paused, RuntimeError, OSError):
                        pass
                row = {"esito": "in pausa", "job_id": current["job_id"]}
            except Exception as exc:
                if interrupted(current["job_id"], exc):
                    row = {"esito": "in pausa", "job_id": current["job_id"], "errore": f"fermata: {exc}"}
                else:
                    row = {"esito": "errore", "errore": f"{type(exc).__name__}: {exc}"}
        row["minuti"] = round((time.time() - started) / 60 + started_row["minuti"], 1)
        row["quando"] = time.strftime("%Y-%m-%d %H:%M")
        state.data["prove"][test] = row
        state.save()
        if row["esito"] == "in pausa":
            print("  in pausa", flush=True)
            paused = True
            break
        if row["esito"] != "ok":
            failed.append(test)
        print(f"  {row['esito']} in {row['minuti']} min {row.get('errore') or ''} {row.get('avvisi') or ''}", flush=True)
        clean(state, [t for t in ids if not state.ok(t)])
    long.STOP = long.ON_JOB = long.LIMIT = long.RESUME = None
    free_gpu()
    return failed, paused


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--controlla", action="store_true")
    ap.add_argument("--run")
    ap.add_argument("--da-capo", dest="fresh", action="store_true")
    ap.add_argument("--pulisci", action="store_true")
    ap.add_argument("--porta", type=int)
    ap.add_argument("--ore", type=float, help="pausa automatica dopo queste ore")
    ap.add_argument("--ferma", nargs="?", const="subito", choices=("subito", "dopo"))
    ap.add_argument("--stato", action="store_true")
    args = ap.parse_args()
    if args.ferma:
        OUT.mkdir(parents=True, exist_ok=True)
        STOP_FILE.write_text(args.ferma, encoding="utf-8")
        print("Pausa richiesta: " + ("entro un minuto." if args.ferma == "subito" else "alla fine della prova in corso."))
        return 0
    if args.stato:
        show(State())
        return 0
    if not (args.controlla or args.run or args.pulisci):
        print(__doc__)
        for key, (text, minutes, _) in TESTS.items():
            print(f"  {key:3} ~{minutes:3} min  {text}")
        print(f"  Totale ~{sum(t[1] for t in TESTS.values()) / 60:.0f} ore (stima, può variare anche del 50%)")
        return 0
    ids = list(TESTS) if args.run in (None, "all") else [t.strip().upper() for t in args.run.split(",")]
    if any(t not in TESTS for t in ids):
        ap.error(f"prove sconosciute: {[t for t in ids if t not in TESTS]}")
    held = lock()  # noqa: F841 (il blocco dura finché il file resta aperto)
    STOP_FILE.unlink(missing_ok=True)      # subito: una pausa chiesta mentre il motore si avvia deve valere
    connect(args.porta, open_app=bool(args.run))
    state = State(args.fresh)
    if args.pulisci:
        clean(state)
        print("Storico pulito.")
        return 0
    if args.run:
        wait_engine()
        stop_leftovers(state)
    problems = ready(ids)
    if args.controlla or problems:
        print("Tutto pronto." if not problems else f"Da sistemare: {', '.join(problems)}")
        return 1 if problems else 0
    # la stessa lista rilanciata dopo una pausa continua, non ricomincia
    redo = args.run != "all" and state.data.get("lista") != ids
    todo = with_bases(state, ids, redo)
    state.data["lista"] = None if args.run == "all" else ids
    for test in todo:
        if state.ok(test):
            state.data["prove"].pop(test)
    if args.run == "all":
        state.data["serie"] = ids
    failed, paused = run_all(state, todo, args.ore)
    STOP_FILE.unlink(missing_ok=True)
    if paused:
        state.save()
        show(state)
        print("In pausa, GPU liberata. Rilancia lo stesso comando per continuare da qui.")
        return 0
    state.data["lista"] = None
    state.save()
    print(f"Riuscite {len(todo) - len(failed)} su {len(todo)}." + (f" Da rivedere: {', '.join(failed)}" if failed else ""))
    print(f"Rapporto: {STATE}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
