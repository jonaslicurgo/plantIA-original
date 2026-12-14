#!/usr/bin/env bash
# SessionStart: garante dependências e injeta um resumo curto do estado do projeto.
# Nunca bloqueia a sessão (sempre sai com 0).
D="${CLAUDE_PROJECT_DIR:-$(git rev-parse --show-toplevel 2>/dev/null)}/.claude/scripts"
"$D/preparar-ambiente.sh" 2>/dev/null
"$D/contexto.sh" 2>/dev/null
echo "Atalhos: .claude/scripts/testes.sh [modulos] | especialistas: skill 'especialistas' | memoria: .claude/memoria/"
exit 0
