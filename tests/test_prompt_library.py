"""Test della libreria parametrica dei prompt."""

import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))

from app.prompt_library import check, load_library, options  # noqa: E402

FAILURES = []


def verify(name, cond, detail=""):
    print(f"[{'PASS' if cond else 'FAIL'}] {name}" + (f" — {detail}" if detail else ""))
    if not cond:
        FAILURES.append(name)


def main() -> int:
    info = check()
    verify("versione presente", bool(info["version"]), info["version"])
    verify("6 sezioni Ref2VA in ordine", info["sections"] == [
        "subject_definitions", "summary", "retention_analysis",
        "detailed_description", "overall_soundscape", "non_diegetic_music"], str(info["sections"]))
    verify("almeno 5 ruoli", len(info["roles"]) >= 5, str(info["roles"]))
    verify("almeno 6 template", len(info["templates"]) >= 6, str(info["templates"]))
    verify("almeno 4 preset", info["presets"] >= 4, str(info["presets"]))
    verify("camere/illuminazioni/musiche", bool(info["cameras"]) and bool(info["lightings"]) and bool(info["musics"]))

    lib = load_library()
    verify("musica 'none' con N/A", lib["musics"]["none"]["score"] == "N/A")
    flags = lib["compose"]["identity_flags"]
    verify("flag identità granulari (volto/indumenti/corporatura)",
        all(k in flags for k in ("face", "outfit", "body")), str(list(flags)))
    verify("flag volto fully_preserved", flags["face"]["retention"] == "fully_preserved")
    verify("flag indumenti partially_preserved", flags["outfit"]["retention"] == "partially_preserved")
    verify("flag corporatura fully_preserved", flags["body"]["retention"] == "fully_preserved")
    verify("ruolo character fully_preserved", lib["roles"]["character"]["retention"] == "fully_preserved")
    tpl_by_id = {t["id"]: t for t in lib["templates"]}
    verify("template outfit_transfer: ruoli noti e scene presente",
           tpl_by_id["outfit_transfer"]["roles"] == ["character", "outfit", "scene"])
    known_roles = set(lib["roles"].keys())
    verify("tutti i template usano solo ruoli noti",
           all(r in known_roles for t in lib["templates"] for r in t["roles"]))
    import re as _re

    known_ph = {"character", "character2", "scene", "outfit", "prop",
                "style", "shot", "movement", "action"}
    ph_used = set()
    for t in lib["templates"]:
        for field in ("summary", "retention", "shots"):
            ph_used |= set(_re.findall(r"\{(\w+)\}", t.get(field) or ""))
    verify("placeholder template tutti noti", ph_used <= known_ph)
    verify("preset 1 usa <Picture N>", "<Picture 1>" in lib["presets"][0]["text"])
    verify("nessun <Image N> nei preset", all("<Image" not in p["text"] for p in lib["presets"]))

    tiers = lib.get("tiers", {})
    verify("6 tier presenti (T0-T5)", all(t in tiers for t in (
        "T0_single_anchor", "T1_subject_environment", "T2_multi_subject",
        "T3_attribute_transfer", "T4_style_transfer", "T5_talking_avatar"
    )))
    cams = set(lib["cameras"].keys())
    verify("allowed_cameras di tutti i tier sono chiavi valide",
           all(c in cams for t in tiers.values() for c in t.get("constraints", {}).get("allowed_cameras", [])))
    av = lib.get("avatar_settings", {})
    verify("avatar_settings completi (backgrounds/framings/modes)",
           bool(av.get("backgrounds")) and bool(av.get("framings")) and bool(av.get("modes")))
    verify("styles presenti (almeno 8)", len(lib.get("styles", {})) >= 8)
    verify("talking_avatar preset con <d>", any("<d>" in p["text"] for p in lib["presets"]))

    try:
        options("cameras")
        verify("options('cameras') OK", True)
    except Exception as exc:
        verify("options('cameras') OK", False, str(exc))

    print()
    if FAILURES:
        print(f"RISULTATO: {len(FAILURES)} FAIL — {FAILURES}")
        return 1
    print("RISULTATO: tutti i check PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())