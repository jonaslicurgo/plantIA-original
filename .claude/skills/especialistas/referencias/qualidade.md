# Testes automatizados e correção de erros
- Durante o desenvolvimento: `.claude/central/scripts/testes.sh mod1 mod2` (só o necessário).
- Antes de publicar: `.claude/central/scripts/testes.sh` (suíte completa, obrigatória).
- A saída mostra resumo e falhas completas; o log integral fica no caminho `log=`.
- Correção: reproduzir → teste que falha → correção mínima → teste passa → registrar em `.claude/memoria/ERROS-E-SOLUCOES.md`.
- Nunca desativar/ignorar teste para obter verde.
