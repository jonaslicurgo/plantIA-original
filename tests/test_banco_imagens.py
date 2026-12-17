"""Banco de fotos licenciadas (API oficial do Unsplash): tudo simulado, sem rede."""

import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

from marketing_organico.__main__ import main as cli
from marketing_organico.banco_imagens import BancoFotos, ErroFotos, Foto, transporte_real

CHAVE = "chave-ficticia-" + "Zq7" * 10
JPEG = b"\xff\xd8\xff\xe0" + b"0" * 2000


def _foto(i, premium=False, raw=None):
    return {
        "id": f"f{i}", "width": 4000, "height": 6000, "color": "#2b5d34",
        "alt_description": f"folha verde {i}", "premium": premium,
        "urls": {"raw": raw or f"https://images.unsplash.com/photo-{i}?ixid=abc", "regular": f"https://images.unsplash.com/photo-{i}?w=1080"},
        "links": {"html": f"https://unsplash.com/photos/f{i}",
                  "download_location": f"https://api.unsplash.com/photos/f{i}/download?ixid=abc"},
        "user": {"name": f"Fotógrafa {i}", "username": f"u{i}", "links": {"html": f"https://unsplash.com/@u{i}"}},
    }


class Falso:
    def __init__(self, restante="49"):
        self.chamadas, self.restante = [], restante
        self.respostas = {}

    def __call__(self, url, cab):
        self.chamadas.append((url, dict(cab)))
        for prefixo, resp in self.respostas.items():
            if url.startswith(prefixo):
                return resp
        if url.startswith("https://api.unsplash.com/search/photos"):
            corpo = {"results": [_foto(1), _foto(2, premium=True), _foto(3, raw="https://plus.unsplash.com/premium_photo-3"), _foto(4)]}
            return 200, {"X-Ratelimit-Remaining": self.restante}, json.dumps(corpo).encode()
        if "/download" in url:
            return 200, {"X-Ratelimit-Remaining": self.restante}, b'{"url": "x"}'
        if url.startswith("https://api.unsplash.com/photos/"):
            return 200, {}, json.dumps(_foto(url.rsplit("/", 1)[1][1:])).encode()
        if url.startswith("https://images.unsplash.com/"):
            return 200, {}, JPEG
        return 404, {}, b"{}"


class BancoDeFotos(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.falso = Falso()
        self.banco = BancoFotos(chave=CHAVE, cache=self.tmp / "cache", transporte=self.falso)

    def test_busca_descarta_premium_e_envia_chave_no_cabecalho(self):
        fotos = self.banco.buscar("monstera", cor="green")
        self.assertEqual([f.id for f in fotos], ["f1", "f4"])
        url, cab = self.falso.chamadas[0]
        self.assertEqual(cab["Authorization"], f"Client-ID {CHAVE}")
        self.assertNotIn(CHAVE, url)
        self.assertIn("orientation=portrait", url)
        self.assertIn("content_filter=high", url)
        self.assertEqual(self.banco.limite_restante, 49)
        self.assertIn("utm_source=planet_ia_marketing", fotos[0].pagina)

    def test_busca_repetida_usa_cache(self):
        self.banco.buscar("monstera")
        self.banco.buscar("monstera")
        self.assertEqual(len(self.falso.chamadas), 1)

    def test_baixar_registra_download_antes_e_grava_manifesto(self):
        foto = self.banco.buscar("monstera")[0]
        destino = self.tmp / "saida"
        arquivo = self.banco.baixar(foto, destino, largura=2160)
        urls = [u for u, _ in self.falso.chamadas]
        self.assertTrue(urls[1].startswith("https://api.unsplash.com/photos/f1/download"))
        self.assertTrue(urls[2].startswith("https://images.unsplash.com/photo-1"))
        self.assertIn("w=2160", urls[2])
        self.assertNotIn("Authorization", self.falso.chamadas[2][1])  # a chave não vai ao servidor de arquivos
        self.assertEqual(arquivo.read_bytes(), JPEG)
        manifesto = json.loads((destino / "LICENCAS-FOTOS.json").read_text())
        self.assertEqual(manifesto[0]["licenca"]["nome"], "Unsplash License")
        self.assertEqual(manifesto[0]["credito"], "Foto: Fotógrafa 1 / Unsplash")
        self.assertEqual(len(manifesto[0]["sha256"]), 64)
        self.assertNotIn(CHAVE, (destino / "LICENCAS-FOTOS.json").read_text())

    def test_baixar_por_id_e_recusa_premium(self):
        self.assertTrue(self.banco.baixar("f7", self.tmp / "s").name.endswith("f7.jpg"))
        with self.assertRaises(ErroFotos):
            self.banco.baixar(Foto.da_api(_foto(9, premium=True)), self.tmp / "s")

    def test_recusa_arquivo_que_nao_e_jpeg(self):
        self.falso.respostas["https://images.unsplash.com/"] = (200, {}, b"<html>")
        with self.assertRaises(ErroFotos) as e:
            self.banco.baixar("f5", self.tmp / "s")
        self.assertEqual(e.exception.tipo, "definitivo")

    def test_erros_classificados(self):
        for status, cab, tipo in ((401, {}, "chave"), (429, {}, "limite"), (403, {"X-Ratelimit-Remaining": "0"}, "limite"),
                                  (503, {}, "temporario"), (400, {}, "definitivo")):
            self.falso.respostas = {"https://api.unsplash.com/search": (status, cab, b"{}")}
            with self.assertRaises(ErroFotos) as e:
                BancoFotos(chave=CHAVE, transporte=self.falso).buscar("x")
            self.assertEqual(e.exception.tipo, tipo, status)

    def test_sem_chave_nao_chama_a_rede(self):
        banco = BancoFotos(transporte=self.falso)
        with self.assertRaises(ErroFotos) as e:
            banco.buscar("x")
        self.assertEqual(e.exception.tipo, "configuracao")
        self.assertEqual(self.falso.chamadas, [])

    def test_modo_proxy_nao_envia_cabecalho(self):
        banco = BancoFotos.from_env({"PLANET_MKT_FOTOS_PROXY": "1", "PLANET_MKT_DADOS": str(self.tmp)}, transporte=self.falso)
        self.assertTrue(banco.configurado)
        self.assertEqual(banco.segredos(), ())
        banco.buscar("x")
        self.assertNotIn("Authorization", self.falso.chamadas[0][1])

    def test_chave_fora_do_repr(self):
        self.assertNotIn(CHAVE, repr(self.banco))
        self.assertEqual(self.banco.segredos(), (CHAVE,))

    def test_transporte_real_so_aceita_hosts_do_banco(self):
        for url in ("https://example.com/x", "http://api.unsplash.com/x", "https://unsplash.com/photos/x"):
            with self.assertRaises(ErroFotos):
                transporte_real(url, {})
        with self.assertRaises(ErroFotos):
            BancoFotos(chave=CHAVE, transporte=self.falso)._api("https://example.com/x")

    def test_cli_status_e_erro_sem_chave(self):
        import os
        with mock.patch.dict("os.environ", {"PLANET_MKT_DADOS": str(self.tmp)}):
            os.environ.pop("PLANET_MKT_FOTOS_CHAVE", None)
            os.environ.pop("PLANET_MKT_FOTOS_PROXY", None)
            saida = io.StringIO()
            with redirect_stdout(saida):
                self.assertEqual(cli(["fotos", "status"]), 0)
            self.assertFalse(json.loads(saida.getvalue())["configurado"])
            saida = io.StringIO()
            with redirect_stdout(saida):
                self.assertEqual(cli(["fotos", "buscar", "monstera"]), 2)
            self.assertEqual(json.loads(saida.getvalue())["erro"], "configuracao")


if __name__ == "__main__":
    unittest.main()
