# Central do ambiente Claude Code — PLANET-IA

Documento interno (não publicado). Criado em 14/12/2026; integrado ao claude-central v1.0.0 no mesmo dia; atualizado para **v2.0.0** em 15/12/2026.

## Integração com o claude-central
- Fonte universal: repositório privado `jonaslicurgo/claude-central` (instalação, atualização, restauração e
  documentação geral ficam lá: `README.md`, `docs/`).
- Gerenciado pela central (não editar aqui): `.claude/central/`, `.claude/skills/especialistas/`, hooks
  `.claude/central/...` no `settings.json` e o bloco `central:` do `CLAUDE.md`.
- Próprio do PLANET-IA (nunca sobrescrito): `.claude/central.conf` (perfil planet-ia), `.claude/memoria/`,
  `.claude/especialistas-projeto/` (regras do PLANET-IA por especialidade), este arquivo.
- Compatibilidade: `.claude/scripts/*.sh` continuam funcionando (encaminham para a central).
- Atualizar: `bash ~/claude-central/atualizar.sh /caminho/plantIA-original` (só versões com tag e testes aprovados).
- Desfazer: `bash ~/claude-central/restaurar.sh /caminho/plantIA-original` ou `git revert` do commit de integração.
- Novos recursos vindos da central: guarda de leitura (bloqueia leitura integral de arquivos > 256 KB e de
  mídia), `resumir.sh` para saídas longas, manifesto de integridade, `ia-local.sh` (modelo local opcional).

## Histórico da configuração inicial (antes da central)

## Inventário
| Item | Caminho | Função |
|---|---|---|
| Hook de início | `.claude/hooks/session-start.sh` + `.claude/settings.json` | Instala dependências se faltarem e injeta resumo curto (~500 tokens) |
| Testes filtrados | `.claude/scripts/testes.sh [modulos]` | Só resumo + falhas; log completo em arquivo |
| Contexto | `.claude/scripts/contexto.sh` | Git + seção "Agora" da memória |
| Consumo | `.claude/scripts/consumo.sh [daily|session|monthly|blocks]` | ccusage 20.1.3 (npm, fixado), dados locais, telemetria desligada |
| Verificação periódica | `.claude/scripts/verificar-ambiente.sh [--sem-testes]` | Saúde do ambiente, sob demanda, sem custo |
| Memória | `.claude/memoria/ESTADO.md`, `DECISOES.md`, `ERROS-E-SOLUCOES.md` | Continuidade entre sessões |
| Especialistas | `.claude/skills/especialistas/` | 25 especialidades em 8 referências carregadas sob demanda |
| Proteções | `permissions.deny` em `.claude/settings.json` | Bloqueia leitura de vídeos (.mp4/.webm/.mov) e `.env` |

## Ferramentas avaliadas (14/12/2026)
| Ferramenta | Decisão | Motivo |
|---|---|---|
| ccusage 20.1.3 (npm, github.com/ccusage/ccusage) | **Adotada** sob demanda via `npx` | Lê só dados locais; telemetria ligada por padrão → o script desliga |
| RTK — Rust Token Killer | Não instalada | Fonte (GitHub/crates.io) bloqueada pela rede do ambiente; o pacote npm `rtk` é OUTRO projeto (ferramenta de release). Substituída por `testes.sh` (medido) |
| Caveman | Não instalada | Fonte bloqueada; npm `caveman` é um motor de templates de 2016 (homônimo). Respostas "telegráficas" também reduzem a clareza dos relatórios |
| Claude-Code-Setup | **Rejeitada** | O pacote npm com esse nome exporta credenciais do Claude Code — risco de segurança |
| Context Mode / Token Savior (PyPI) | Rejeitadas | `context-mode` do PyPI é projeto não relacionado; `token-savior` 1.0.0 sem maturidade comprovada |
| Token Optimizer MCP 2.17.0 | Rejeitada | Sem atualização desde 10/2025; redundante com filtros determinísticos |
| Claude-Mem 17.4.1 | Rejeitada | Comprime memória chamando modelo extra e roda serviço residente → aumenta consumo; memória em arquivos cobre a necessidade |
| Headroom (headroom-ai 0.46) | Rejeitada | Funciona como intermediário das chamadas ao modelo: credenciais e código passariam por ele |
| OmniRoute 3.8.55 | Rejeitada | Roteia para outros provedores: envio de código privado a terceiros e risco com termos de uso |
| Ollama + modelos locais | Não instalado | Sem GPU (4 vCPU, 15 GB), contêiner efêmero (modelos de GBs baixados a cada sessão) e ollama.com bloqueado. Viável só em computador próprio |
| Serena MCP 2.1.0 (PyPI) | Não habilitada | Acrescenta dezenas de ferramentas ao contexto de toda sessão; Grep + leitura seletiva bastam para este projeto (533 arquivos) |
| Context7 4.9.9 | Não habilitado | Documentação de bibliotecas pela internet; pouco uso neste projeto; custo fixo de ferramentas |
| Task-Observer | Não encontrado em fonte oficial verificável | — |
| "Opus 5" | Não existe com esse nome | Família atual: Opus 5.5 / Sonnet 5.5 / Haiku 5.5 / Fable 5.2. Esta sessão usa Opus 5.5. Modelo não é plugin |

## Medições reais (mesmo modelo, mesmo contêiner, 14/12/2026)
| Medida | Antes | Depois |
|---|---|---|
| Saída da suíte completa (265 testes, OK) | 33.416 bytes (~8,4 mil tokens) | 100 bytes (~25 tokens) |
| Sessão nova: módulos de teste quebrados por falta de dependência | 36 de 40 | 0 (hook instala em ~5 s) |
| Contexto fixo dos especialistas | — | 358 bytes (descrição de 1 skill) |
| Resumo injetado no início | — | ~1,9 KB (~500 tokens) |
Estimativa de tokens = bytes/4 (aproximação). Falhas continuam exibidas por completo (verificado com teste proposital).
O valor em US$ do ccusage é equivalente de API, não a cobrança do plano.

## Manutenção
- Verificar: `.claude/scripts/verificar-ambiente.sh` (sob demanda; nada agendado, nenhum custo).
- Atualizar ccusage: trocar `V=` em `consumo.sh` após conferir a versão em registry.npmjs.org/ccusage.
- Revisar esta tabela a cada trimestre.

## Restauração / desinstalação
- Remover tudo: apagar `.claude/settings.json`, `.claude/hooks/`, `.claude/scripts/`, `.claude/memoria/`,
  `.claude/skills/especialistas/`, `.claude/CENTRAL.md` e a seção "Fluxo eficiente" do `CLAUDE.md`.
- Ou reverter o commit de criação (`git revert <commit>`). Backup do estado anterior = histórico git
  (commit `a633f76`). A skill `pwa-installation-specialist` pré-existente não foi alterada.
- Telemetria do ccusage: `npx ccusage@20.1.3 telemetry disable`.
