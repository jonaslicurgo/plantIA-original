# Histórico de erros e soluções (sintoma → causa → solução)

- Sessão nova: 36 módulos de teste falham com `ModuleNotFoundError: fastapi` →
  contêiner novo sem dependências → resolvido pelo hook de início
  (`.claude/scripts/preparar-ambiente.sh`).
- Teste do PWA com logout 401 em http local → cookie `Secure` → usar
  `PLANET_INSECURE_LOCAL_HTTP=1` (ver `docs/PENDENCIAS-LANCAMENTO.md`).
