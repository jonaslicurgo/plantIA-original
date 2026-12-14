#!/usr/bin/env bash
# Verificação periódica sob demanda (sem custos). Uso: verificar-ambiente.sh [--sem-testes]
D="$(dirname "$0")"; cd "$(git -C "$D" rev-parse --show-toplevel)" || exit 2
echo "== ferramentas =="; claude --version 2>/dev/null; python3 --version; node --version 2>/dev/null
"$D/preparar-ambiente.sh"
echo "== configuracao =="; python3 -c "import json;json.load(open('.claude/settings.json'));print('settings.json: ok')"
for f in .claude/memoria/ESTADO.md .claude/CENTRAL.md .claude/skills/especialistas/SKILL.md; do [ -f "$f" ] && echo "ok $f" || echo "FALTA $f"; done
echo "== tamanho do contexto fixo =="; wc -c CLAUDE.md | awk '{print "CLAUDE.md: "$1" bytes (~"int($1/4)" tokens)"}'
[ "${1:-}" = "--sem-testes" ] || { echo "== testes =="; "$D/testes.sh"; }
