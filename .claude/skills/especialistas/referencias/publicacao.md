# Infra e DevOps, Git e GitHub, Railway e publicação, automação, backup
- Seguir o fluxo de branches e a janela de manutenção definidos no `CLAUDE.md` do projeto.
- Publicação: backup → testes completos → staging → produção → validação → rollback se preciso. Produção só com autorização expressa.
- Railway: deploy por branch; variáveis de ambiente no painel, nunca no código; volume com backup antes de mudanças.
- Git: commits pequenos e descritivos; sem force-push em branch compartilhada; nunca commitar segredos.
- Automação: scripts determinísticos em vez de tokens; nada agendado que gere custo sem autorização; nunca programar indisponibilidade.
- Backup/recuperação: testar a restauração, não só o backup; registrar onde ficam e como restaurar.
- Comandos de saída longa: `.claude/central/scripts/resumir.sh <comando>`.
