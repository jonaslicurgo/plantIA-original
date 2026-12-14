#!/usr/bin/env bash
# Resumo compacto para retomar o trabalho sem reler o projeto inteiro.
cd "$(git -C "$(dirname "$0")" rev-parse --show-toplevel)" || exit 0
echo "== git =="; git status -sb 2>/dev/null | head -1
echo "alterados: $(git status --porcelain 2>/dev/null | wc -l)"
git log --oneline -5 2>/dev/null
echo "== estado (.claude/memoria/ESTADO.md) =="
sed -n '/^## Agora/,/^## Historico/p' .claude/memoria/ESTADO.md 2>/dev/null | grep -v '^## Historico' | head -30
