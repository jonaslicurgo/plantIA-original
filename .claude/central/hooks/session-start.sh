#!/usr/bin/env bash
# SessionStart: garante dependências e injeta um resumo curto do estado do projeto.
# Nunca bloqueia a sessão (sempre sai com 0).
S="$(cd "$(dirname "$0")/../scripts" && pwd)"
"$S/preparar-ambiente.sh" 2>/dev/null
"$S/contexto.sh" 2>/dev/null
echo "Central: testes -> .claude/central/scripts/testes.sh [modulos] | comandos longos -> resumir.sh | skill 'especialistas' | /ultracode <missao> (agentes) | memoria em .claude/memoria/"
exit 0
