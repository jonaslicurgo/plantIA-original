"""Auditoria de segurança (M-20261216-135717-54a5 / T18): reprodução local de achados.

Os testes marcados com expectedFailure descrevem o comportamento CORRETO e hoje falham,
porque reproduzem o achado. Quando a correção for aplicada, o unittest acusa
"unexpected success": remova então o decorador para que o teste passe a proteger contra regressão.
"""

import unittest

from fastapi.testclient import TestClient
from sqlalchemy import text

import test_regression as fixture

# Atrás da plataforma, o servidor recebe a conexão de um endereço privado do proxy;
# o visitante real só aparece no X-Forwarded-For (é isso que security.client_ip usa).
PROXY_PEER = ("10.250.0.7", 44321)


def visitor(n):
    return {"X-Forwarded-For": f"81.2.69.{n}"}


class SharedProxyAddressRateLimits(unittest.TestCase):
    def setUp(self):
        with fixture.get_engine().begin() as db:
            db.execute(text("DELETE FROM rate_windows"))
        self.addCleanup(self._clean)

    def _clean(self):
        with fixture.get_engine().begin() as db:
            db.execute(text("DELETE FROM rate_windows"))

    def test_google_start_limit_is_per_visitor_not_per_proxy(self):
        # plantia/api/auth.py:179 usa request.client.host (endereço do proxy), não client_ip():
        # 12 visitantes distintos esgotam o login com Google de todos por 1 minuto.
        client = TestClient(fixture.app, base_url="https://testserver", client=PROXY_PEER,
                            follow_redirects=False)
        for n in range(1, 13):
            client.get("/conta/google", headers=visitor(n))
        innocent = client.get("/conta/google", headers=visitor(200))
        self.assertNotEqual(innocent.status_code, 429)

    def test_admin_login_limit_is_per_visitor_not_per_proxy(self):
        # plantia/admin_auth.py:39 e :86 usam request.client.host: 8 tentativas de qualquer
        # origem por minuto bloqueiam o acesso administrativo do proprietário.
        client = TestClient(fixture.app, base_url="https://admin.testserver", client=PROXY_PEER,
                            follow_redirects=False)
        origin = {"Origin": "https://admin.testserver"}
        for n in range(1, 9):
            client.post("/admin/entrar", data={"email": f"x{n}@example.com", "password": "wrong-password-123"},
                        headers={**origin, **visitor(n)})
        owner = client.post("/admin/entrar", data={"email": "owner@example.com", "password": "wrong-password-123"},
                            headers={**origin, **visitor(201)})
        self.assertNotEqual(owner.status_code, 429)


if __name__ == "__main__":
    unittest.main()
