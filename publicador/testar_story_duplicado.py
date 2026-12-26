"""Story de outra peça não conta como publicado (26/12: ficha-zoom 13:30 confundida com a camomila publicada às 13:29)."""
import datetime, json, pathlib, sys, tempfile, unittest
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import publicar as P


class StoryDuplicado(unittest.TestCase):
    def setUp(self):
        self.tmp = pathlib.Path(tempfile.mkdtemp()); self.antigo = P.ESTADO; P.ESTADO = self.tmp
        (self.tmp / "2026-12-26_1030_story_camomila.json").write_text(json.dumps(
            {"instagram": {"id": "111", "etapa": "publicado"}, "facebook": {"id": "222", "etapa": "publicado"}}))
        q = datetime.datetime(2026, 12, 26, 13, 30, tzinfo=P.TZ)
        self.p = {"formato": "story", "_chave": "2026-12-26_1330_story_ficha", "_quando": q}
        self.antiga_call = P.call

    def tearDown(self):
        P.ESTADO = self.antigo; P.call = self.antiga_call

    def test_ig_ignora_story_de_outra_peca(self):
        P.call = lambda *a, **k: {"data": [{"id": "111", "timestamp": "2026-12-26T16:29:05+0000"}]}
        self.assertIsNone(P.ig_existente(self.p))

    def test_ig_reconhece_story_proprio(self):
        P.call = lambda *a, **k: {"data": [{"id": "333", "timestamp": "2026-12-26T16:29:05+0000"}, {"id": "111", "timestamp": "2026-12-26T16:29:05+0000"}]}
        self.assertEqual(P.ig_existente(self.p)["id"], "333")

    def test_fb_ignora_story_de_outra_peca(self):
        P.call = lambda *a, **k: {"data": [{"post_id": "222", "creation_time": "2026-12-26T16:29:16+0000"}]}
        self.assertIsNone(P.fb_existente(self.p, "x"))

    def test_estado_da_propria_peca_nao_bloqueia(self):
        (self.tmp / "2026-12-26_1330_story_ficha.json").write_text(json.dumps({"instagram": {"id": "333"}}))
        P.call = lambda *a, **k: {"data": [{"id": "333", "timestamp": "2026-12-26T16:29:05+0000"}]}
        self.assertEqual(P.ig_existente(self.p)["id"], "333")


if __name__ == "__main__":
    unittest.main()
