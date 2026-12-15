#!/usr/bin/env bash
# Quadro de missões da central (fila, dependências, travas, custos, notas). Ajuda: missao.sh --help
D="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PY=""; for c in python3 python py; do command -v "$c" >/dev/null 2>&1 && "$c" -c "import sys" >/dev/null 2>&1 && { PY="$c"; break; }; done
[ -n "$PY" ] || { echo "ERRO: Python 3 é necessário" >&2; exit 1; }
: "${CENTRAL_PROJETO:=$(cd "$D/../../.." && pwd)}"; export CENTRAL_PROJETO
exec "$PY" "$D/missao.py" "$@"
