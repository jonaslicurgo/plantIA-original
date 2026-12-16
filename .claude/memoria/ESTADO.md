# Estado do projeto PLANET-IA (memória persistente)

Regras desta memória: sem senhas, chaves, tokens ou dados de clientes. Atualize
"Agora" ao fim de cada tarefa (máx. ~30 linhas). Detalhes antigos vão para
"Historico" de forma resumida. O hook de início de sessão mostra só "Agora".

## Agora
- 16/12 (M-20261216-135717, auditoria final): botão "Instalar aplicativo" nos 12 idiomas (f5e2421); iPhone sem regressão (guia compacto aprovado em 09/12, conferido por emulação em produção e staging; teste físico pendente). Correções: teto global de IA conta só chamadas reais e é configurável (PLANET_AI_GLOBAL_HOURLY); limites do Google/admin pelo IP do visitante; .gitignore .env.* (c1beb34). Novos testes de auditoria (segurança, pagamentos, IA, dados). Staging 509fcca (362 OK); produção 4b8bed0 INALTERADA. Pontos de restauração: tags locais restauracao-*-2026-12-16. Parecer: NÃO APTO para venda paga até B1/B2 jurídico, backups e decisão do uso justo do Premium. Relatório privado: marketing `25-auditoria-final/RELATORIO-FINAL.md`. Preservação: docs/FUNCIONALIDADES-PRESERVADAS.md.
- 15/12 (M-20261215-143726, vistoria): ALERTA — adesivo de terceiros (mascote "AKU SIAP.") + transição com tela preta em ~20,3–22,2 s em TODOS os vídeos de 32 s, no vídeo-mestre (no ar na página de vendas) e em `apresentacao`; aguarda decisão do proprietário (não alterado). Vídeos de 18 s limpos e usados no lançamento. Marketing `24-vistoria-materiais/` (relatórios, cópias corrigidas, PRONTOS-PARA-PUBLICAR por rede, capa do FB e banner do YT recompostos). Vitrine republicada (1797349088-5858).
- 15/12: dados empresariais oficiais recebidos e registrados no repositório privado de marketing (`00-PRIVADO/DADOS-EMPRESARIAIS.md`); D1–D6 preenchidos em JURIDICO-CORRECOES; regra do e-mail único no CLAUDE.md. Falta D7–D23, o CNAE (contador) e o advogado. Nada publicado.
- 15/12 (M-20261215-022447, parada no limite de orçamento de 300 mil tokens): rastreamento de origem com consentimento em dev (501886f, desligado por padrão, 291 testes, QA feito); marketing `23-lancamento-oficial/` com perfis, 14 primeiras publicações, campanha R$ 100 PAUSADA, correções jurídicas (sem aprovação jurídica), QA, cronograma e lista única de pendências. Pendentes: T12 painel consolidado (vitrine não republicada; correção das legendas só no rascunho), T13 mídia paga (aprovação do proprietário). Anúncios e vendas bloqueados até B1–B4/B5.
- Status: produção em `4b8bed0` (app, publicado 14/12 à noite com o guia compacto do iPhone; antes `732f9ae`) e página de vendas em `9ee25da` (14/12/2026). Desenvolvimento em `planet-ia-desenvolvimento`.
- Janela de manutenção: segundas 22h–23h (Brasília), a partir de 14/12/2026.
- 14/12 ~16h40: domínio oficial do app ativado. PLANET_PUBLIC_ORIGIN=https://app-planet.meuqi.ia.br; PLANET_LEGACY_ORIGINS mantém o endereço antigo funcionando. Página de vendas (planet.meuqi.ia.br) aponta para app-planet.
- Validado: login inválido 401 e origem forjada 403 nos dois endereços, cadastro inválido 400, Google aceita o callback de app-planet (cliente de produção ...igp4p), webhook live responde, URLs de checkout derivam da origem pública.
- PLANET_CANONICAL_REDIRECT ainda DESLIGADO: ativar após login Google real em app-planet (guia, seção 4, passo 5).
- Credenciais Google: produção ...igp4p; staging (lucky-vitality) ...6ihrb. Android não usa client ID próprio.
- Backups: limite do plano (10 por volume) atingido; novo backup recusado. Último: 41f25e31 (14/12 15:12). Excluir backups antigos exige autorização.
- 14/12 15h: regressão de instalação após troca de domínio corrigida em dev (7240174) e staging (9656d55); produção ainda NÃO publicada (aguarda teste físico no S25 via staging). Causa: o início logado tinha um cartão-convite (2º botão) que se esconde por localStorage, vazio no domínio novo; e o domínio novo ainda não tem engajamento no Chrome (instalador nativo liberado só depois). Correção: sem cartão-convite, link do rodapé só onde não há botão, espera de até 3 s pelo nativo.
- Aparelhos com o app instalado pelo domínio antigo: desinstalar e instalar de novo por app-planet. Não ativar PLANET_CANONICAL_REDIRECT enquanto houver apps instalados pelo domínio antigo (sairiam do escopo).
- 14/12: teste físico no S25 (staging) APROVADO para a instalação direta. Acrescentado painel "Instalando o PLANET-IA" (edebe60 dev / 2d83742 staging): feedback imediato, botões bloqueados, conclusão só por appinstalled, cancelado/falha por eventos do navegador, recuperação em 60 s, 12 idiomas. Produção ainda NÃO publicada.
- 14/12: teste físico apontou painel antes da confirmação nativa. Corrigido (6e528a4 dev / 732f9ae staging): painel só após userChoice "accepted", fecha no appinstalled; cancelar não mostra painel. Navegadores internos: WeChat, Messenger, Threads, Pinterest, X, KakaoTalk, NAVER reconhecidos; iPhone sem "Safari/" no UA = navegador interno. Produção ainda NÃO publicada.
- 14/12 ~16h (Brasília): teste físico S25 aprovado; as três correções de instalação PUBLICADAS na produção (main 8c54033 -> 732f9ae). Pós-publicação: health, login 401, origem forjada 403, cadastro 400, Google aceita callback app-planet, webhook live 400 sem assinatura, fluxos de instalação e navegadores internos 0 falhas, instalável. Rollback: main de volta a 8c54033. Backup novo recusado (limite do plano).
- 14/12: iPhone volta ao guia compacto aprovado fisicamente em 09/12 (d1e0b0e): 3 passos curtos, janela no alto, "Abrir como App Web" (21639b1 dev / 4b8bed0 staging). Android/computador/navegadores internos idênticos (comparação de HTML). Produção ainda NÃO publicada; aguarda teste no iPhone. Nota: em 10/12 o relatório citou d66e4fe como versão do iPhone por engano.
- iPhone com app instalado pelo domínio antigo: apagar o ícone e instalar de novo por app-planet.
- 14/12: investigação "instalação direta no iPhone" concluída, sem alterar código. Nenhuma página web consegue abrir uma confirmação de instalação no iOS/Safari: não existe beforeinstallprompt nem navigator.install, a WebKit se opõe à Web Install API, e navigator.share não oferece "Adicionar à Tela de Início". A experiência igual à do Android só é possível com um app nativo na App Store (Smart App Banner + "Obter"). Isso exige custo anual da Apple, revisão (diretriz 4.2) e decisão sobre pagamentos dentro do app. Aguarda decisão do proprietário. O guia compacto continua só no staging (4b8bed0).
- 14/12 (noite): guia compacto do iPhone PUBLICADO na produção com autorização (main 732f9ae -> 4b8bed0). Android intacto (pwa-install.js idêntico). Pós-publicação: health 200 nos dois endereços, login 401, origem forjada 403, cadastro 400, webhook live 400, Google com cliente de produção, instalação e navegadores internos 0 falhas, 1 oferta por página nos 12 idiomas, iPhone 3 passos sem rolagem, instalável. Backup novo recusado (limite do plano). Rollback: main de volta a 732f9ae.
- Plano das lojas (Google Play e App Store): docs/PLANO-LOJAS.md. Aguarda decisões e autorização de custos.
- Testes: 272 passando (1 ignorado).
- Aguardando proprietário: login Google real, redirecionamento, limpeza de backups, _dmarc (opcional), billing da IA, dados jurídicos, GitHub privado.
- 15/12: claude-central atualizado para v2.0.0 (50 agentes, /ultracode, skills audiovisuais) — só `.claude/` e `CLAUDE.md`; app intacto.
- 15/12: missão /ultracode "Lançamento comercial" (M-20261215-012254-d084) concluída no repositório de marketing, branch `claude/lancamento-comercial` (pasta 22-lancamento-comercial: painel, calendário 30 dias, materiais por plataforma, tráfego pago NÃO ativado, FAQ, jornada, conformidade). Bloqueios jurídicos em produção: termos ainda "Minuta", sem identificação do vendedor (razão social/CNPJ/endereço), sem encarregado de dados e sem canal de arrependimento. App sem medição de conversão nem registro de UTM. T5 (ativar mídia paga) aguarda aprovação do proprietário. App intacto.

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
