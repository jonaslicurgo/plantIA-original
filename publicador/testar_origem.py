"""Falha ao buscar a mídia com o servidor de origem fora do ar é passageira (Reel da calêndula, 26/12, Facebook)."""
import pathlib, sys, unittest
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import publicar as P


class Origem(unittest.TestCase):
    def test_503_da_origem_e_passageiro(self):
        c = '{"debug_info":{"retriable":false,"type":"FileUrlProcessingError","message":"Unable to fetch media from URL, got status code: 503 Service Unavailable"}}'
        self.assertTrue(P.origem_indisponivel(c))

    def test_404_da_origem_e_permanente(self):
        c = '{"debug_info":{"retriable":false,"type":"FileUrlProcessingError","message":"Unable to fetch media from URL, got status code: 404 Not Found"}}'
        self.assertFalse(P.origem_indisponivel(c))

    def test_outro_erro(self):
        self.assertFalse(P.origem_indisponivel('{"error":{"code":100}}'))
        self.assertFalse(P.origem_indisponivel("nao e json"))


if __name__ == "__main__":
    unittest.main()
