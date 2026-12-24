#!/usr/bin/env python3
"""Testes das travas do PLANET-IA Video Studio:  python3 -m unittest testes_estudio  (nesta pasta)."""
import json, subprocess, sys, tempfile, unittest
from pathlib import Path

AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI))
import trilhas as TR  # noqa: E402
import video_studio as VS  # noqa: E402


def tom(destino, bpm=110, seg=12):
    """Clique de metrônomo em `bpm` para testar a análise de batidas."""
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i",
                    f"aevalsrc='0.8*sin(2*PI*1000*t)*exp(-60*mod(t,{60 / bpm}))':s=22050:d={seg}", str(destino)], check=True)


class Travas(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.reg_original, self.ent_original = TR.REGISTRO, TR.ENTRADA
        TR.REGISTRO, TR.ENTRADA = self.tmp / "registro.json", self.tmp / "entrada"
        self.audio = self.tmp / "clique.wav"; tom(self.audio)

    def tearDown(self):
        TR.REGISTRO, TR.ENTRADA = self.reg_original, self.ent_original

    def test_recusa_trilha_sem_licenca(self):
        with self.assertRaises(SystemExit):
            TR.registrar(self.audio, "X", "Y", "meta-sound-collection", "", "print", "instagram")
        with self.assertRaises(SystemExit):
            TR.registrar(self.audio, "X", "Y", "meta-sound-collection", "licença", "", "instagram")

    def test_recusa_origem_desconhecida(self):
        with self.assertRaises(SystemExit):
            TR.registrar(self.audio, "Sucesso do momento", "Gravadora", "radio", "nenhuma", "x", "instagram")

    def test_meta_so_instagram_e_facebook(self):
        with self.assertRaises(SystemExit):
            TR.registrar(self.audio, "Faixa", "Autor", "meta-sound-collection", "Sound Collection", "print", "instagram,tiktok")
        tid = TR.registrar(self.audio, "Faixa", "Autor", "meta-sound-collection", "Sound Collection", "print", "instagram,facebook")
        self.assertTrue(TR.obter(tid, "instagram"))
        with self.assertRaises(SystemExit):
            TR.obter(tid, "tiktok")

    def test_arquivo_alterado_exige_novo_registro(self):
        tid = TR.registrar(self.audio, "Faixa", "Autor", "meta-sound-collection", "Sound Collection", "print", "instagram")
        (TR.ENTRADA / "clique.wav").write_bytes(b"outro")
        with self.assertRaises(SystemExit):
            TR.obter(tid, "instagram")

    def test_andamento(self):
        a = TR.analisar(self.audio)
        self.assertAlmostEqual(a["bpm"], 110, delta=0.6)

    def test_publicacao_exige_aprovacao_do_proprietario(self):
        d = self.tmp / "peca"; d.mkdir(); (d / "reel.mp4").write_bytes(b"video")
        self.assertFalse(VS.pode_publicar(d))
        (d / "aprovacao.json").write_text(json.dumps({"aprovado_por": "outro", "sha256_video": TR.sha256(d / "reel.mp4")}))
        self.assertFalse(VS.pode_publicar(d))
        (d / "aprovacao.json").write_text(json.dumps({"aprovado_por": "proprietario", "sha256_video": TR.sha256(d / "reel.mp4")}))
        self.assertTrue(VS.pode_publicar(d))
        (d / "reel.mp4").write_bytes(b"video editado")
        self.assertFalse(VS.pode_publicar(d))

    def test_roteiros_validos(self):
        for r in (AQUI / "reels").glob("*.json"):
            d = json.loads(r.read_text())
            ts = [f["t"] for f in d["falas"]]
            self.assertEqual(ts, sorted(ts), r.name)
            self.assertTrue(all(0 <= f.get("y", 1400) <= 1700 for f in d["falas"]), r.name)
            texto = " ".join(f["texto"] for f in d["falas"]).lower()
            for proibido in ("cura", "garantid", "100%", "comestível", "pode comer", "trata "):
                self.assertNotIn(proibido, texto, r.name)


if __name__ == "__main__":
    unittest.main()
