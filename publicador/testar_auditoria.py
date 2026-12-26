#!/usr/bin/env python3
"""Testes offline da trava de auditoria criativa (não chamam a Meta). Uso: python3 publicador/testar_auditoria.py"""
import hashlib, json, pathlib, sys, tempfile, unittest
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import publicar as P

NOTAS = {c: 4 for c in P.CRITERIOS_AUDITORIA}


class Auditoria(unittest.TestCase):
    def setUp(self):
        self.d = pathlib.Path(tempfile.mkdtemp()); (self.d / "arte.jpg").write_bytes(b"arte")
        self.p = {"data": "2026-12-29", "formato": "feed", "imagem": "arte.jpg", "_pasta": self.d}

    def grava(self, **k):
        a = {"veredito": "APROVADA", "auditor": "auditor-criativo", "produzido_por": "designer-grafico", "notas": dict(NOTAS),
             "sha256": {"arte.jpg": hashlib.sha256(b"arte").hexdigest()}}
        a.update(k); (self.d / "auditoria.json").write_text(json.dumps(a))

    def test_pecas_anteriores_nao_mudam(self):
        self.assertEqual(P.regra_auditoria(dict(self.p, data="2026-12-28")), [])

    def test_sem_auditoria_bloqueia(self):
        self.assertTrue(P.regra_auditoria(self.p))

    def test_aprovada_passa(self):
        self.grava(); self.assertEqual(P.regra_auditoria(self.p), [])

    def test_reprovada_bloqueia(self):
        self.grava(veredito="REPROVADA"); self.assertTrue(P.regra_auditoria(self.p))

    def test_autoaprovacao_bloqueia(self):
        self.grava(auditor="designer-grafico"); self.assertTrue(P.regra_auditoria(self.p))

    def test_nota_baixa_bloqueia(self):
        self.grava(notas=dict(NOTAS, originalidade=2)); self.assertTrue(P.regra_auditoria(self.p))
        self.grava(notas={c: 3.5 for c in P.CRITERIOS_AUDITORIA}); self.assertTrue(P.regra_auditoria(self.p))

    def test_arquivo_trocado_depois_bloqueia(self):
        self.grava(); (self.d / "arte.jpg").write_bytes(b"outra"); self.assertTrue(P.regra_auditoria(self.p))

    def test_reel_exige_nota_de_edicao(self):
        (self.d / "reel.mp4").write_bytes(b"v"); p = dict(self.p, formato="reel", video="reel.mp4")
        sha = {"arte.jpg": hashlib.sha256(b"arte").hexdigest(), "reel.mp4": hashlib.sha256(b"v").hexdigest()}
        self.grava(sha256=sha); self.assertTrue(P.regra_auditoria(p))
        self.grava(sha256=sha, notas=dict(NOTAS, edicao_video=4)); self.assertEqual(P.regra_auditoria(p), [])


if __name__ == "__main__":
    unittest.main()
