#!/usr/bin/env bash
# PreToolUse (Read): bloqueia leitura integral de arquivos grandes ou binários de mídia.
# Sem Python disponível, libera (nunca impede o trabalho por falha própria).
D="$(cd "$(dirname "$0")" && pwd)"; . "$D/../scripts/lib.sh" >/dev/null 2>&1
[ -z "$PY" ] && exit 0
LEITURA_LIMITE_KB="$LEITURA_LIMITE_KB" "$PY" "$D/guarda_leitura.py"
