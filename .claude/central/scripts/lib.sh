#!/usr/bin/env bash
# Funções comuns da central. Carrega a configuração do projeto (.claude/central.conf).
CENTRAL_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
RAIZ="$(git -C "$CENTRAL_DIR" rev-parse --show-toplevel 2>/dev/null || (cd "$CENTRAL_DIR/../.." && pwd))"
PY=""; for c in python3 python py; do command -v "$c" >/dev/null 2>&1 && "$c" -c "import sys" >/dev/null 2>&1 && { PY="$c"; break; }; done
# Padrões (podem ser sobrescritos no central.conf do projeto)
PROJETO_NOME="$(basename "$RAIZ")"
TESTES_TODOS=""; TESTES_MODULOS=""; TESTES_FORMATO="generico"; TESTES_AMBIENTE=""
PREP_VERIFICAR=""; PREP_INSTALAR=""
CONTEXTO_LINHAS=40; LEITURA_LIMITE_KB=256
LOG_DIR="${TMPDIR:-/tmp}"
[ -f "$RAIZ/.claude/central.conf" ] && . "$RAIZ/.claude/central.conf"
cd "$RAIZ" || exit 2
