#!/usr/bin/env bash
# Instala as dependências do projeto somente se faltarem (idempotente, silencioso).
cd "$(git -C "$(dirname "$0")" rev-parse --show-toplevel)" || exit 0
if python3 -c "import fastapi, sqlalchemy, argon2, httpx" 2>/dev/null; then
  echo "dependencias: ok"; exit 0; fi
if pip install -q --disable-pip-version-check --root-user-action=ignore -r requirements-test.txt >/dev/null 2>&1; then
  echo "dependencias: instaladas agora"
else echo "dependencias: FALHA na instalacao (rode: pip install -r requirements-test.txt)"; fi
exit 0
