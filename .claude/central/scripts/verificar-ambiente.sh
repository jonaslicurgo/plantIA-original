#!/usr/bin/env bash
# Verificação sob demanda (sem custo, nada agendado). Uso: verificar-ambiente.sh [--sem-testes]
D="$(dirname "$0")"; . "$D/lib.sh"
echo "== central =="; echo "versao: $(cat "$CENTRAL_DIR/VERSION" 2>/dev/null) origem: $(cat "$CENTRAL_DIR/ORIGEM" 2>/dev/null)"
echo "== ferramentas =="; claude --version 2>/dev/null || echo "claude: nao encontrado no PATH"
[ -n "$PY" ] && "$PY" --version; node --version 2>/dev/null
"$D/preparar-ambiente.sh"
echo "== integridade =="; RUIM=0
if [ -f "$CENTRAL_DIR/MANIFESTO" ]; then
  while read -r h f; do [ -f "$RAIZ/$f" ] || { echo "FALTA $f"; RUIM=1; continue; }
    [ "$(cksum <"$RAIZ/$f" | cut -d' ' -f1)" = "$h" ] || { echo "ALTERADO localmente: $f"; RUIM=1; }; done <"$CENTRAL_DIR/MANIFESTO"
  [ $RUIM -eq 0 ] && echo "arquivos gerenciados: ok"
fi
[ -n "$PY" ] && "$PY" -c "import json;json.load(open('.claude/settings.json'));print('settings.json: ok')"
for f in .claude/memoria/ESTADO.md .claude/skills/especialistas/SKILL.md; do [ -f "$f" ] && echo "ok $f" || echo "FALTA $f"; done
[ -f CLAUDE.md ] && wc -c CLAUDE.md | awk '{print "CLAUDE.md: "$1" bytes (~"int($1/4)" tokens fixos por sessao)"}'
[ "${1:-}" = "--sem-testes" ] || { [ -n "$TESTES_TODOS" ] && { echo "== testes =="; "$D/testes.sh"; }; }
exit $RUIM
