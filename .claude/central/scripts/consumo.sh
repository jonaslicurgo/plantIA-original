#!/usr/bin/env bash
# Consumo de tokens a partir dos dados LOCAIS do Claude Code (ccusage, versão fixada).
# Uso: consumo.sh [daily|session|monthly|blocks]   (padrão: session)
# A telemetria do ccusage vem ligada por padrão: é desligada antes de cada uso.
V=20.1.3; CMD="${1:-session}"
command -v npx >/dev/null || { echo "npx (Node.js) nao encontrado"; exit 2; }
npx -y "ccusage@$V" telemetry disable >/dev/null 2>&1
DO_NOT_TRACK=1 npx -y "ccusage@$V" "$CMD" --offline --compact 2>/dev/null | tail -25
