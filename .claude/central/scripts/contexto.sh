#!/usr/bin/env bash
# Resumo compacto para retomar o trabalho sem reler o projeto.
. "$(dirname "$0")/lib.sh"
echo "== $PROJETO_NOME =="; git status -sb 2>/dev/null | head -1
echo "alterados: $(git status --porcelain 2>/dev/null | wc -l)"; git log --oneline -5 2>/dev/null
if [ -f .claude/memoria/ESTADO.md ]; then
  echo "== estado (.claude/memoria/ESTADO.md) =="
  sed -n '/^## Agora/,/^## Hist[oó]rico/p' .claude/memoria/ESTADO.md | grep -v -E '^## Hist[oó]rico' | head -"$CONTEXTO_LINHAS"
fi
