#!/usr/bin/env bash
# Executa QUALQUER comando e mostra só o essencial (evita despejar logs longos no contexto).
# Uso: resumir.sh [-n LINHAS] comando args...   (padrão: 30 linhas finais + linhas de erro)
set -u; N=30; [ "${1:-}" = "-n" ] && { N="$2"; shift 2; }
[ $# -eq 0 ] && { echo "uso: resumir.sh [-n linhas] comando..."; exit 2; }
LOG="${TMPDIR:-/tmp}/resumir-$(date +%Y%m%d-%H%M%S)-$$.log"
"$@" >"$LOG" 2>&1; RC=$?
TOT=$(wc -l <"$LOG")
if [ "$TOT" -le $((N*2)) ]; then cat "$LOG"
else
  echo "[$TOT linhas; mostrando erros e as $N finais]"
  grep -n -i -E "error|erro|fail|falh|exception|traceback|fatal|denied|warn" "$LOG" | head -40
  echo "--- final ---"; tail -"$N" "$LOG"
fi
echo "rc=$RC log=$LOG"; exit $RC
