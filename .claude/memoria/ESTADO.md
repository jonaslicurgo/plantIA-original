# Estado do projeto PLANET-IA (memória persistente)

Regras desta memória: sem senhas, chaves, tokens ou dados de clientes. Atualize
"Agora" ao fim de cada tarefa (máx. ~30 linhas). Detalhes antigos vão para
"Historico" de forma resumida. O hook de início de sessão mostra só "Agora".

## Agora
- Status: produção em `f2682e4` (app) e página de vendas em `8b90641` (14/12/2026). Desenvolvimento em `planet-ia-desenvolvimento`.
- Janela de manutenção: segundas 22h–23h (Brasília), a partir de 14/12/2026.
- Última tarefa (14/12/2026): cabeçalho mobile aprovado (vendas e app), botões que quebram linha, redirecionamento opcional de domínio (`PLANET_CANONICAL_REDIRECT`), `app-planet` registrado no Railway.
- Testes: 266 passando (1 ignorado). Validação visual: `mob.cjs`/`resp2.cjs` 12 idiomas, 0 falhas.
- 14/12 16h: DNS de planet e app-planet ativos, certificados HTTPS válidos (Railway). planet.meuqi.ia.br já serve a página de vendas.
- app-planet: NÃO divulgar ainda; falta Google OAuth (origem + callback) e então PLANET_PUBLIC_ORIGIN, PLANET_CANONICAL_REDIRECT=1 e appUrl em config.js.
- Aguardando proprietário: Google OAuth para app-planet, _dmarc (opcional), billing da IA, dados jurídicos, GitHub privado, backup automático.
- Ativação do domínio do app: `docs/GUIA-DO-PROPRIETARIO.md` (seção 4).

## Mapa rápido (evita reexplorar)
- Backend: `plantia/` (API web em Python, SQL via ORM, modelos em `plantia/models`, rotas em `plantia/api`).
- Textos do app: `plantia/locales/*.json` (12 idiomas) e `plantia/locales/legal`.
- Página de vendas: `pagina-vendas/site/` (textos em `site/i18n/`), vídeo-mestre protegido.
- Android: `android/PlantIAAndroid`. Operação: `ops/staging`, `ops/production`, `scripts/`.
- Testes: `tests/` (unittest). Guia do proprietário: `docs/GUIA-DO-PROPRIETARIO.md`.

## Historico
- 14/12/2026: criada a central `.claude/` (scripts, memória, especialistas, hook de sessão).
- 14/12/2026: migrado para o claude-central v1.0.0 (perfil planet-ia; regras próprias em `.claude/especialistas-projeto/`).
