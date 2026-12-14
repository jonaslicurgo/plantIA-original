#!/usr/bin/env bash
# Relatório de consumo de tokens a partir dos dados LOCAIS do Claude Code (ccusage).
# Uso: consumo.sh [daily|session|monthly|blocks] -- padrão: session
# Versão fixada; telemetria do ccusage é desligada antes de cada uso.
V=20.1.3; CMD="${1:-session}"
npx -y "ccusage@$V" telemetry disable >/dev/null 2>&1
DO_NOT_TRACK=1 npx -y "ccusage@$V" "$CMD" --offline --compact 2>/dev/null | tail -25
