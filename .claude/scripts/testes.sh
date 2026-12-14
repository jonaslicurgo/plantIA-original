#!/usr/bin/env bash
# Executa testes e mostra só o essencial (resumo + falhas). Log completo salvo em arquivo.
# Uso: testes.sh                 -> suíte completa (obrigatória antes de publicar)
#      testes.sh test_pix ...    -> só os módulos indicados (desenvolvimento)
set -u
cd "$(git -C "$(dirname "$0")" rev-parse --show-toplevel)" || exit 2
LOG="${TMPDIR:-/tmp}/planetia-testes-$(date +%Y%m%d-%H%M%S).log"
if [ $# -eq 0 ]; then CMD=(python -m unittest discover -s tests)
else MODS=(); for m in "$@"; do m="${m%.py}"; m="${m#tests/}"; MODS+=("$m"); done
     CMD=(python -m unittest "${MODS[@]}"); export PYTHONPATH="tests:${PYTHONPATH:-}"; fi
INICIO=$(date +%s)
PYTHONWARNINGS=ignore::ResourceWarning "${CMD[@]}" >"$LOG" 2>&1; RC=$?
DUR=$(( $(date +%s) - INICIO ))
if [ $RC -ne 0 ]; then
  # Blocos de falha/erro completos, sem o ruído de log das execuções que passaram
  awk '/^=+$/ && length($0)>=50 {p=1} p && /^Ran [0-9]+ tests/ {p=0} p' "$LOG" | head -400
  grep -E "^(ModuleNotFoundError|ImportError)" "$LOG" | sort | uniq -c | head -20
fi
grep -E "^Ran [0-9]+ tests" "$LOG"; tail -1 "$LOG"
echo "tempo=${DUR}s rc=${RC} log=${LOG}"
exit $RC
