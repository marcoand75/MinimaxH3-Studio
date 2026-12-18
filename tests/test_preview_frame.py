"""Test del decoder dei frame binari di preview dal WS del motore ComfyUI."""

import base64
import json
import struct
import sys
import unittest

sys.path.insert(0, "E:\\PWA\\MinimaxH3-Studio")
from app.comfy_client import decode_preview_frame

PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
JPEG_MAGIC = b"\xff\xd8\xff\xe0"


class PreviewFrameTest(unittest.TestCase):
    def test_preview_image_with_metadata(self):
        # 1. PREVIEW_IMAGE_WITH_METADATA (tipo 4): [4B len meta][json][immagine]
        meta = json.dumps({"node_id": "137", "prompt_id": "abc", "image_type": "image/jpeg"}).encode()
        img = JPEG_MAGIC + b"\x00" * 64
        frame4 = struct.pack(">I", 4) + struct.pack(">I", len(meta)) + meta + img
        out4 = decode_preview_frame(frame4)
        meta2 = json.dumps({"node_id": "9"}).encode()
        frame4_png = struct.pack(">I", 4) + struct.pack(">I", len(meta2)) + meta2 + PNG_MAGIC + b"\x00" * 32
        out4_png = decode_preview_frame(frame4_png)
        self.assertIsNotNone(out4)
        self.assertTrue(out4.startswith("data:image/jpeg;base64,"))
        self.assertIsNotNone(out4_png)
        self.assertTrue(out4_png.startswith("data:image/png;base64,"))
        self.assertEqual(base64.b64decode(out4.split(",", 1)[1]), img)

    def test_preview_image_legacy(self):
        # 2. PREVIEW_IMAGE legacy (tipo 1): [4B tipo img][immagine]
        frame1 = struct.pack(">I", 1) + struct.pack(">I", 1) + JPEG_MAGIC + b"\x11" * 16
        out1 = decode_preview_frame(frame1)
        self.assertIsNotNone(out1)
        self.assertTrue(out1.startswith("data:image/jpeg;base64,"))

    def test_unencoded_preview_image(self):
        # 3. UNENCODED_PREVIEW_IMAGE (tipo 2): immagine raw
        frame2 = struct.pack(">I", 2) + PNG_MAGIC + b"\x22" * 16
        out2 = decode_preview_frame(frame2)
        self.assertIsNotNone(out2)
        self.assertTrue(out2.startswith("data:image/png;base64,"))

    def test_non_preview_messages_ignored(self):
        # 4. Messaggi non-preview: ignorati
        self.assertIsNone(decode_preview_frame(struct.pack(">I", 3) + b"hello world"))
        self.assertIsNone(decode_preview_frame(b'{"type":"progress"}'))
        self.assertIsNone(decode_preview_frame(struct.pack(">I", 4) + b"\x00\x00"))


if __name__ == "__main__":
    unittest.main()