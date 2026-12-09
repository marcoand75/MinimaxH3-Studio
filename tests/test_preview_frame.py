"""Test del decoder dei frame binari di preview dal WS del motore ComfyUI."""

import base64
import json
import struct
import sys

sys.path.insert(0, "E:\\PWA\\MinimaxH3-Studio")
from app.comfy_client import decode_preview_frame

passed = failed = 0


def check(name, cond):
    global passed, failed
    if cond:
        passed += 1
        print("[PASS]", name)
    else:
        failed += 1
        print("[FAIL]", name)


PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
JPEG_MAGIC = b"\xff\xd8\xff\xe0"

# 1. PREVIEW_IMAGE_WITH_METADATA (tipo 4): [4B len meta][json][immagine]
meta = json.dumps({"node_id": "137", "prompt_id": "abc", "image_type": "image/jpeg"}).encode()
img = JPEG_MAGIC + b"\x00" * 64
frame4 = struct.pack(">I", 4) + struct.pack(">I", len(meta)) + meta + img
out4 = decode_preview_frame(frame4)
meta2 = json.dumps({"node_id": "9"}).encode()
frame4_png = struct.pack(">I", 4) + struct.pack(">I", len(meta2)) + meta2 + PNG_MAGIC + b"\x00" * 32
out4_png = decode_preview_frame(frame4_png)
check("tipo 4 (con metadata): data URL JPEG", out4 is not None and out4.startswith("data:image/jpeg;base64,"))
check("tipo 4 (con metadata): data URL PNG", out4_png is not None and out4_png.startswith("data:image/png;base64,"))
check("tipo 4: payload immagine corretto", out4 is not None and base64.b64decode(out4.split(",", 1)[1]) == img)

# 2. PREVIEW_IMAGE legacy (tipo 1): [4B tipo img][immagine]
frame1 = struct.pack(">I", 1) + struct.pack(">I", 1) + JPEG_MAGIC + b"\x11" * 16
out1 = decode_preview_frame(frame1)
check("tipo 1 (legacy): data URL JPEG", out1 is not None and out1.startswith("data:image/jpeg;base64,"))

# 3. UNENCODED_PREVIEW_IMAGE (tipo 2): immagine raw
frame2 = struct.pack(">I", 2) + PNG_MAGIC + b"\x22" * 16
out2 = decode_preview_frame(frame2)
check("tipo 2 (unencoded): data URL PNG", out2 is not None and out2.startswith("data:image/png;base64,"))

# 4. Messaggi non-preview: ignorati
check("tipo sconosciuto (3=TEXT): None", decode_preview_frame(struct.pack(">I", 3) + b"hello world") is None)
check("JSON testuale troppo corto: None", decode_preview_frame(b'{"type":"progress"}') is None)
check("frame troncato: None", decode_preview_frame(struct.pack(">I", 4) + b"\x00\x00") is None)

print("RISULTATO:", passed, "PASS,", failed, "FAIL")
sys.exit(1 if failed else 0)