"""Música da biblioteca comercial do Instagram anexada ao Reel (audio_configuration), com reserva na trilha própria."""
import json, pathlib, sys, tempfile, unittest
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import publicar as P


class Musica(unittest.TestCase):
    def setUp(self):
        self.antigos = (P.call, P.ig_existente, P.esperar_container, P.PERSISTIR[0], P.alerta)
        P.ig_existente = lambda p: None; P.esperar_container = lambda cid: None; P.PERSISTIR[0] = lambda: None
        self.alertas = []; P.alerta = self.alertas.append
        self.p = {"formato": "reel", "_chave": "k", "video": "reel.mp4", "video_instagram": "reel-ig.mp4", "imagem": "capa.jpg",
                  "legenda": "com música", "legenda_sem_musica": "trilha própria",
                  "musica_instagram": {"audio_id": "123", "audio_volume": 30, "video_volume": 100}}
        self.url = lambda f: "https://x/" + f
        self.posts = []

    def tearDown(self):
        P.call, P.ig_existente, P.esperar_container, P.PERSISTIR[0], P.alerta = self.antigos

    def fake(self, recusa=False):
        def call(method, path, params=None, *a, **k):
            if path.endswith("/media"):
                self.posts.append(dict(params))
                if recusa and "audio_configuration" in params:
                    raise P.ErroMeta("HTTP 400: audio not available", False)
                return {"id": "c1"}
            if path.endswith("/media_publish"):
                return {"id": "m1"}
            return {"permalink": "https://instagram/p/1"}
        P.call = call

    def test_anexa_musica_e_usa_video_sem_trilha(self):
        self.fake(); P.publicar_ig(self.p, self.url, False, {})
        prm = self.posts[0]
        self.assertEqual(prm["video_url"], "https://x/reel-ig.mp4")
        self.assertEqual(json.loads(prm["audio_configuration"]), {"audio_id": "123", "audio_volume": 30, "video_volume": 100})

    def test_musica_recusada_publica_com_trilha_propria(self):
        self.fake(recusa=True); est = {}
        r = P.publicar_ig(self.p, self.url, False, est)
        self.assertEqual(r["id"], "m1"); self.assertEqual(len(self.posts), 2)
        self.assertNotIn("audio_configuration", self.posts[1])
        self.assertEqual(self.posts[1]["video_url"], "https://x/reel.mp4")
        self.assertEqual(self.posts[1]["caption"], "trilha própria")
        self.assertTrue(est["sem_musica"]); self.assertEqual(len(self.alertas), 1)

    def test_sem_musica_mantem_comportamento(self):
        self.fake(); p = {k: v for k, v in self.p.items() if k not in ("musica_instagram", "video_instagram")}
        P.publicar_ig(p, self.url, False, {})
        self.assertEqual(self.posts[0]["video_url"], "https://x/reel.mp4"); self.assertNotIn("audio_configuration", self.posts[0])

    def test_validacao(self):
        d = pathlib.Path(tempfile.mkdtemp())
        p = dict(self.p, _pasta=d, musica_instagram={"audio_id": "abc"})
        self.assertTrue(any("audio_id" in e for e in P.validar(p)))
        self.assertTrue(any("video_instagram" in e for e in P.validar(p)))


if __name__ == "__main__":
    unittest.main()
