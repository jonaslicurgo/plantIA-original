# PLANET-IA — regras próprias (complementam a referência universal 'frontend.md' da central)
- App: `plantia/templates`, `plantia/static`; página de vendas: `pagina-vendas/site/`.
- Design aprovado não pode ser redesenhado; corrigir só o defeito.
- Responsividade: 320–1920 px, retrato e paisagem, 12 idiomas, árabe RTL; "Entrar" e "Criar minha conta grátis" sempre visíveis.
- i18n: toda mudança de texto nos 12 arquivos ao mesmo tempo (`plantia/locales/*.json` e `pagina-vendas/site/i18n/`). Conferir que as chaves batem em todos.
- Público-alvo com pouca familiaridade digital: textos simples, botões claros.
- Android: `android/PlantIAAndroid`; iOS: ver `docs/IOS-ESTUDO.md`. PWA: skill `pwa-installation-specialist`.
- Vídeo-mestre: nunca alterar (ver `docs/VIDEO-MESTRE.md`).
- Validação visual: Playwright/Chromium já instalado no ambiente; capturas só quando necessário.
