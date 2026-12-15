# Estado do projeto PLANET-IA (memória persistente)

Regras desta memória: sem senhas, chaves, tokens ou dados de clientes. Atualize
"Agora" ao fim de cada tarefa (máx. ~30 linhas). Detalhes antigos vão para
"Historico" de forma resumida. O hook de início de sessão mostra só "Agora".

## Agora
- Status: aplicativo em produção (`main` → Railway). Desenvolvimento em `planet-ia-desenvolvimento`.
- Janela de manutenção: segundas 22h–23h (Brasília), a partir de 14/12/2026.
- Última tarefa (15/12/2026): central atualizada para v2.0.0 (50 agentes, /ultracode, skills audiovisuais); app intacto, 265 testes OK.
- Último commit do app antes disso: "Restaura vídeo-mestre original e corrige responsividade".
- Testes: 265 testes, todos passando (1 ignorado) em 14/12/2026, ~52 s.
- Pendência obrigatória antes de vender: validação no staging (contratação, código por e-mail,
  cartão e Pix em Sandbox) — `docs/ROTEIRO-TESTES-SANDBOX.md`.
- Pendências não essenciais: `docs/PENDENCIAS-LANCAMENTO.md`.
- Próxima tarefa planejada: definida pelo proprietário (consolidar na janela de segunda).

## Mapa rápido (evita reexplorar)
- Backend: `plantia/` (API web em Python, SQL via ORM, modelos em `plantia/models`, rotas em `plantia/api`).
- Textos do app: `plantia/locales/*.json` (12 idiomas) e `plantia/locales/legal`.
- Página de vendas: `pagina-vendas/site/` (textos em `site/i18n/`), vídeo-mestre protegido.
- Android: `android/PlantIAAndroid`. Operação: `ops/staging`, `ops/production`, `scripts/`.
- Testes: `tests/` (unittest). Guia do proprietário: `docs/GUIA-DO-PROPRIETARIO.md`.

## Historico
- 14/12/2026: criada a central `.claude/` (scripts, memória, especialistas, hook de sessão).
- 14/12/2026: migrado para o claude-central v1.0.0 (perfil planet-ia; regras próprias em `.claude/especialistas-projeto/`).
- 15/12/2026: central v1.0.0 → v2.0.0 via `atualizar.sh` (105 testes da central OK antes de instalar).
