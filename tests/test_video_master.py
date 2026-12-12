"""Integridade do vídeo-mestre aprovado: o filme da página de vendas não pode ser alterado sem autorização expressa do proprietário."""

import hashlib
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VIDEOS = ROOT / "pagina-vendas" / "site" / "videos"
# Hashes do vídeo-mestre original aprovado (ver docs/VIDEO-MESTRE.md).
MASTER = {
    "planet-ia-br-1080.mp4": (10180704, "1a4566e627e1971cc74b5f2c21d6bf57bd9043d2971c6cf98460544ea1d46e2a"),
    "planet-ia-br-720.mp4": (4567127, "5a48d85595bcb5bc803a401a8625a7ce5afd851489c0fe5d2322f686bf386fcf"),
}


@unittest.skipUnless(VIDEOS.is_dir(), "página de vendas ausente nesta árvore")
class VideoMaster(unittest.TestCase):
    def test_sales_page_videos_are_the_approved_master(self):
        for name, (size, digest) in MASTER.items():
            data = (VIDEOS / name).read_bytes()
            self.assertEqual(len(data), size, name)
            self.assertEqual(hashlib.sha256(data).hexdigest(), digest, name)

    def test_captions_exist_for_the_12_languages(self):
        for code in ("br", "en", "es", "fr", "de", "it", "hi", "id", "ar", "ja", "ko", "zh-Hans"):
            self.assertTrue((VIDEOS / f"planet-ia-{code}.vtt").is_file(), code)


if __name__ == "__main__":
    unittest.main()
