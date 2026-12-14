# Segurança, auditoria de código, privacidade e conformidade
- Nunca expor credenciais; nunca registrar dados pessoais em logs, memória ou commits; `.env` fora do Git.
- Auditoria: autenticação, sessão/cookies (Secure, HttpOnly, SameSite), autorização por recurso, validação de entrada, injeção (SQL, HTML, comandos), limites de uso, dependências vulneráveis.
- Textos públicos sem detalhes internos (fornecedores, arquitetura) quando o projeto exigir.
- Privacidade (LGPD/GDPR): minimização, base legal, exclusão de conta, exportação de dados, retenção definida.
- Revisão de diff: skill `security-review` ou `code-review` em nível baixo/médio para economizar.
