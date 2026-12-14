# PLANET-IA — regras próprias (complementam a referência universal 'publicacao.md' da central)
- Branches: `planet-ia-desenvolvimento` → `claude/candidato-staging` → `main` (produção, deploy automático).
- Publicação somente na janela (segunda 22h–23h) e com autorização: backup do volume → testes completos → staging → `main` → validação → rollback se preciso. Detalhes: `docs/GUIA-DO-PROPRIETARIO.md`, `docs/PUBLICACAO-PRODUCAO.md`.
- Nunca publicar em produção, mudar variáveis de produção ou banco sem autorização expressa.
- Git: commits pequenos e descritivos; nada de force-push; nunca commitar `.env` ou segredos.
- Automação: preferir scripts determinísticos (`scripts/`, `.claude/scripts/`) a gastar tokens.
- Nunca programar indisponibilidade automática do aplicativo.
