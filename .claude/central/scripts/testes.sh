#!/usr/bin/env bash
# Executa testes mostrando só o essencial: resumo + falhas completas. Log integral em arquivo.
# Uso: testes.sh               -> suíte completa (TESTES_TODOS)
#      testes.sh mod1 mod2     -> só os módulos (TESTES_MODULOS + argumentos)
set -u; . "$(dirname "$0")/lib.sh"
if [ -z "$TESTES_TODOS" ]; then echo "Configure TESTES_TODOS em .claude/central.conf"; exit 2; fi
LOG="$LOG_DIR/${PROJETO_NOME}-testes-$(date +%Y%m%d-%H%M%S).log"
for v in $TESTES_AMBIENTE; do export "$v"; done
INICIO=$(date +%s)
if [ $# -eq 0 ]; then bash -c "$TESTES_TODOS" >"$LOG" 2>&1; RC=$?
else
  A=(); for m in "$@"; do m="${m%.py}"; [ "$TESTES_FORMATO" = unittest ] && m="${m#tests/}"; A+=("$m"); done
  bash -c "${TESTES_MODULOS:-$TESTES_TODOS} \"\$@\"" _ "${A[@]}" >"$LOG" 2>&1; RC=$?
fi
DUR=$(( $(date +%s) - INICIO ))
if [ $RC -ne 0 ]; then
  case "$TESTES_FORMATO" in
    unittest) awk '/^=+$/ && length($0)>=50 {p=1} p && /^Ran [0-9]+ tests/ {p=0} p' "$LOG" | head -400
              grep -E "^(ModuleNotFoundError|ImportError)" "$LOG" | sort | uniq -c | head -20 ;;
    pytest)   awk '/^=+ (FAILURES|ERRORS) =+$/{p=1} p' "$LOG" | head -400 ;;
    *)        grep -n -i -E "fail|error|exception|assert" "$LOG" | head -80; echo "--- final do log ---"; tail -40 "$LOG" ;;
  esac
fi
case "$TESTES_FORMATO" in
  unittest) grep -E "^Ran [0-9]+ tests" "$LOG"; tail -1 "$LOG" ;;
  pytest)   tail -1 "$LOG" ;;
  *)        [ $RC -eq 0 ] && tail -3 "$LOG" ;;
esac
echo "tempo=${DUR}s rc=${RC} log=${LOG}"
exit $RC
