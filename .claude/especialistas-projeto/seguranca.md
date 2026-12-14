# PLANET-IA — regras próprias (complementam a referência universal 'seguranca.md' da central)
- Nunca expor credenciais; nunca registrar dados pessoais em logs, memória ou commits.
- Textos públicos, metadados, comentários HTML, erros e e-mails sem fornecedores/arquitetura (`tests/test_public_disclosure.py`).
- Auditoria: revisar autenticação (`security.py`, `admin_auth.py`, `google_login.py`), sessão/cookies, validação de entrada, autorização por conta, limites de uso.
- Privacidade: exclusão de conta (`tests/test_account_deletion.py`), documentos jurídicos em `plantia/locales/legal` (12 idiomas).
- Para revisar um diff: skill `security-review` ou `code-review` (nível baixo/médio para economizar).
