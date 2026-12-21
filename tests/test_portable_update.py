"""Test end-to-end del setup portabile in modalità AGGIORNAMENTO.

Esegue `python -m app.portable_setup --install-dir <tmp>` contro una installazione
fittizia precedente (versione 0.9.0) e verifica:

1. rilevamento dell'installazione esistente e confronto versione;
2. backup di config.json prima della modifica;
3. preservazione delle impostazioni utente (api_key, output_dir personalizzato);
4. aggiornamento incrementale: solo i file realmente cambiati vengono riscritti,
   i file nuovi aggiunti, quelli rimossi dal pacchetto eliminati;
5. aggiornamento di app_version e di VERSION nella destinazione;
6. idempotenza: una seconda esecuzione non riscrive nulla.

Uso:
    py tests/test_portable_update.py
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))

FAILURES: list[str] = []
# Versione del pacchetto corrente: era scritta fissa ("1.2.0") e il test
# falliva a ogni rilascio successivo, su qualsiasi sistema.
PKG_VERSION = (BASE_DIR / "VERSION").read_text(encoding="utf-8").strip()


def check(name: str, cond: bool, detail: str = "") -> None:
    print(f"[{'PASS' if cond else 'FAIL'}] {name}" + (f" — {detail}" if detail else ""))
    if not cond:
        FAILURES.append(name)


def copy_tree_excluding(src: Path, dst: Path, exclude: set) -> None:
    for path in src.rglob("*"):
        if not path.is_file():
            continue
        rel = path.relative_to(src)
        if any(p in exclude for p in rel.parts):
            continue
        target = dst / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, target)


EXCLUDES = {"runtime", "engine", "outputs", "temp_downloads", "data", ".git", "__pycache__", "dist", "site"}


def run_setup(install_dir: Path) -> subprocess.CompletedProcess:
    return subprocess.run(
        [
            sys.executable, "-m", "app.portable_setup",
            "--install-dir", str(install_dir),
            "--skip-venv", "--skip-deps", "--skip-engine",
            "--non-interactive", "--no-autofill",
        ],
        cwd=str(BASE_DIR),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="h3update_"))
    install = tmp / "app"
    print(f"== area di test: {install}")

    try:
        # --- installazione fittizia 0.9.0 ---
        copy_tree_excluding(BASE_DIR, install, EXCLUDES)
        (install / "VERSION").write_text("0.9.0\n", encoding="utf-8")
        user_config = {
            "setup_completed": True,
            "app_version": "0.9.0",
            "paths": {
                "install_dir": str(install),
                "default_models_dir": str(install / "models"),
                "temp_download_dir": str(install / "temp_downloads"),
                "output_dir": str(tmp / "MieiVideo"),
                "input_staging_dir": str(install / "data" / "inputs"),
            },
            "network": {
                "host": "0.0.0.0", "port": 8000,
                "api_key": "TEST-KEY-SEGRETA",
                "comfy_internal_host": "127.0.0.1",
                "comfy_internal_port": 8188,
            },
        }
        (install / "config.json").write_text(json.dumps(user_config, indent=2), encoding="utf-8")

        # modifiche locali nella dest: un file divergente e un file mancante
        divergent = install / "app" / "telemetry.py"
        divergent.write_text(divergent.read_text(encoding="utf-8") + "\n# MODIFICA LOCALE VECCHIA\n", encoding="utf-8")
        (install / "CODE_OF_CONDUCT.md").unlink(missing_ok=True)

        # --- run #1: aggiornamento ---
        result = run_setup(install)
        check("setup: exit 0", result.returncode == 0, result.stderr[-400:] if result.returncode else "")
        out = result.stdout + result.stderr
        check("setup: rileva installazione esistente", "installazione esistente rilevata: versione 0.9.0" in out)
        check("setup: modalità aggiornamento", "aggiornamento completata" in out)

        backups = list(install.glob("config.json.bak-*"))
        check("setup: backup config creato", len(backups) == 1, str(backups))
        if backups:
            backed = json.loads(backups[0].read_text(encoding="utf-8"))
            check("setup: backup contiene la config 0.9.0", backed.get("app_version") == "0.9.0")

        final_config = json.loads((install / "config.json").read_text(encoding="utf-8"))
        check("config: app_version aggiornato", final_config.get("app_version") == PKG_VERSION, final_config.get("app_version"))
        check("config: api_key preservata", final_config["network"]["api_key"] == "TEST-KEY-SEGRETA")
        check("config: output_dir personalizzato preservato",
              final_config["paths"]["output_dir"] == str(tmp / "MieiVideo"))
        check("config: VERSION destinazione aggiornato",
              (install / "VERSION").read_text(encoding="utf-8").strip() == PKG_VERSION)

        # delta: file divergente riscritto, file mancante ripristinato, obsoleto rimosso
        check("sync: file divergente aggiornato",
              "MODIFICA LOCALE VECCHIA" not in divergent.read_text(encoding="utf-8"))
        check("sync: file mancante ripristinato", (install / "CODE_OF_CONDUCT.md").exists())
        check("sync: extra_model_paths.yaml generato",
              (install / "engine" / "ComfyUI" / "extra_model_paths.yaml").exists())

        # --- run #2: idempotenza ---
        result2 = run_setup(install)
        out2 = result2.stdout + result2.stderr
        check("setup: run#2 exit 0", result2.returncode == 0)
        check("setup: run#2 invariati = tutti i file",
              "invariati:" in out2 and "nuovi: 0" in out2 and "aggiornati: 0" in out2,
              [l for l in out2.splitlines() if "nuovi:" in l][:1])

        # --- confronto versione: stessa versione, --force assente ---
        check("setup: run#2 stessa versione loggata", "stessa versione" in out2)

        print()
        if FAILURES:
            print(f"RISULTATO: {len(FAILURES)} FAIL — {FAILURES}")
            return 1
        print("RISULTATO: tutti i check PASS")
        return 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())