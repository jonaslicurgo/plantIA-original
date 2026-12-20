#!/usr/bin/env python3
"""Testes offline da regra permanente de marketing (não chamam a Meta). Uso: python3 publicador/testar_regra.py"""
import pathlib, sys, unittest
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import publicar as P

BOA = ("Tire uma foto e o aplicativo PLANET-IA mostra a espécie e os cuidados. Experimente grátis!\n"
       "👉 Acesse pelo link na bio.")
BOA_FB = BOA.replace("👉 Acesse pelo link na bio.", f"👉 {P.LINK_VENDAS}")


def peca(**k):
    base = {"data": "2026-12-20", "formato": "feed", "titulo": "Você conhece essa planta?", "legenda": BOA,
            "legenda_facebook": BOA_FB}
    base.update(k)
    return base


class RegraMarketing(unittest.TestCase):
    def test_peca_conforme_passa(self):
        self.assertEqual(P.regra_marketing(peca()), [])
        self.assertEqual(P.regra_link(peca()), [])

    def test_publicacao_generica_e_recusada(self):
        generica = "🌿 Bom dia! Qual planta alegra sua casa? 👉 Acesse pelo link na bio."
        erros = P.regra_marketing(peca(legenda=generica, legenda_facebook=generica + " " + P.LINK_VENDAS))
        for motivo in ("aplicativo", "foto", "grátis", "PLANET-IA"):
            self.assertTrue(any(motivo in e for e in erros), (motivo, erros))

    def test_promessas_proibidas(self):
        for texto in ("O app cura sua planta", "Diagnóstico garantido pela foto", "Descubra se a planta é segura para consumo",
                      "Resultado 100% certo", "Folhas comestíveis"):
            erros = P.regra_marketing(peca(legenda=BOA + " " + texto, legenda_facebook=BOA_FB))
            self.assertTrue(any(e.startswith("texto com") for e in erros), texto)

    def test_story_exige_conferencia(self):
        self.assertTrue(P.regra_marketing({"data": "2026-12-20", "formato": "story"}))
        self.assertEqual(P.regra_marketing({"data": "2026-12-20", "formato": "story", "regra_marketing": True}), [])

    def test_pecas_antigas_nao_mudam(self):
        self.assertEqual(P.regra_marketing(peca(data="2026-12-19", legenda="Bom dia")), [])

    def test_fila_atual_conforme(self):
        for p in P.carregar_fila():
            if p.get("data", "") >= P.REGRA_APP_DESDE:
                self.assertEqual(P.validar(p), [], p["_chave"])


class Dimensoes(unittest.TestCase):
    def test_jpeg_e_png(self):
        import tempfile, struct, zlib
        d = pathlib.Path(tempfile.mkdtemp())
        png = b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 13) + b"IHDR" + struct.pack(">II", 1080, 1920) + b"\x08\x02\x00\x00\x00"
        (d / "a.png").write_bytes(png + b"\x00" * 8)
        self.assertEqual(P.dimensoes_imagem(d / "a.png"), (1080, 1920))
        self.assertEqual(P.regra_dimensoes({"formato": "story", "imagem": "a.png", "_pasta": d}), [])
        self.assertTrue(P.regra_dimensoes({"formato": "feed", "imagem": "a.png", "_pasta": d}))

    def test_fila_inteira_com_dimensoes_corretas(self):
        for p in P.carregar_fila():
            self.assertEqual(P.regra_dimensoes(p), [], p["_chave"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
