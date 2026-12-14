# PLANET-IA — regras próprias (complementam a referência universal 'qualidade.md' da central)
- Durante o desenvolvimento: `.claude/central/scripts/testes.sh test_modulo1 test_modulo2` (só o necessário).
- Antes de commit de publicação: `.claude/central/scripts/testes.sh` (suíte completa, obrigatória).
- A saída mostra só resumo e falhas; o log completo fica no caminho indicado em `log=`.
- Correção de erro: reproduzir → teste que falha → correção mínima → teste passa → registrar em `.claude/memoria/ERROS-E-SOLUCOES.md`.
- Nunca desativar/ignorar teste para obter verde.
