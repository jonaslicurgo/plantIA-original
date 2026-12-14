#!/usr/bin/env bash
# Usa um modelo LOCAL (Ollama) para tarefas simples, sem custo e sem sair da máquina.
# Endereço fixo em 127.0.0.1: este script NUNCA envia conteúdo para fora do computador.
# Uso: ia-local.sh status
#      ia-local.sh resumir|classificar|extrair|traduzir ARQUIVO [instrução extra]
set -u; PORTA="${OLLAMA_PORTA:-11434}"; URL="http://127.0.0.1:$PORTA"
MODELO="${IA_LOCAL_MODELO:-qwen2.5-coder:7b}"; MAX_KB="${IA_LOCAL_MAX_KB:-64}"
PY=""; for c in python3 python py; do command -v "$c" >/dev/null 2>&1 && "$c" -c "import sys" >/dev/null 2>&1 && { PY="$c"; break; }; done
ok(){ curl -s --max-time 3 "$URL/api/tags" >/dev/null 2>&1; }
case "${1:-}" in
  status) if ok; then echo "ollama ativo em $URL"; curl -s "$URL/api/tags" | "$PY" -c "import json,sys;[print(' -',m['name']) for m in json.load(sys.stdin).get('models',[])]"
          else echo "ollama indisponivel em $URL (instale pelo site oficial e rode 'ollama serve'; ver docs/MODELOS-LOCAIS.md)"; exit 3; fi ;;
  resumir|classificar|extrair|traduzir)
    ARQ="${2:-}"; [ -f "$ARQ" ] || { echo "arquivo nao encontrado: $ARQ"; exit 2; }
    ok || { echo "ollama indisponivel em $URL — use o Claude normalmente"; exit 3; }
    [ "$(wc -c <"$ARQ")" -gt $((MAX_KB*1024)) ] && { echo "arquivo maior que ${MAX_KB} KB; divida antes"; exit 2; }
    case "$1" in resumir) T="Resuma em português, em tópicos curtos:";; classificar) T="Classifique o conteúdo a seguir e justifique em uma linha:";;
      extrair) T="Extraia os dados estruturados (JSON) do conteúdo a seguir:";; traduzir) T="Tradução preliminar para português (será revisada):";; esac
    "$PY" - "$MODELO" "$T ${3:-}" "$ARQ" <<'PYEOF' | curl -s --max-time 600 "$URL/api/generate" -H 'Content-Type: application/json' -d @- | "$PY" -c "import json,sys;print(json.load(sys.stdin).get('response','(sem resposta)'))"
import json,sys
m,t,a=sys.argv[1:4]
print(json.dumps({"model":m,"prompt":t+"\n\n"+open(a,encoding="utf-8",errors="replace").read(),"stream":False}))
PYEOF
    ;;
  *) sed -n '2,6p' "$0"; exit 2 ;;
esac
