# Relatório de publicação em produção — PLANET-IA (11/12/2026)

## 1. Situação final

| Item | Situação |
|---|---|
| Versão publicada | Commit `36eaf66`. Avanço direto da main a partir de `db82202`, sem merge. É exatamente o candidato testado no staging. |
| Deploy Railway | `49f4166e` **SUCCESS** (11/12, 02:19 UTC). Inicialização sem erro; nenhuma resposta 5xx desde então. |
| Aplicativo | https://plantia-original-production.up.railway.app |
| Painel administrativo | https://admin-planet.meuqi.ia.br/admin/entrar |
| Backup | Volume `/data`: snapshot `1381ee8f` (11/12, 02:13 UTC, 372 MB, igual ao volume), travado sem expiração. Snapshots anteriores: 07/12 e 09/12. |
| Rollback | Reimplantar o deploy `a7836efc` (commit db82202) no Railway, mantendo o volume. O código antigo ignora a tabela nova (validado). Não precisa restaurar backup. |

Nenhuma cobrança real foi feita. Nenhuma credencial live foi usada nos testes.

## 2. Testes executados

### 2.1 Automatizados
- Suíte completa no commit publicado: **247 testes, todos OK** (1 ignorado por depender de ambiente externo).
- Migração no mesmo banco, nos três passos: código de produção antigo → código novo → código antigo (rollback).
  - Cadastro e páginas funcionaram em todos os passos.
  - `PRAGMA integrity_check` = ok.
  - Nenhum dado perdido.

### 2.2 Reais no Stripe Sandbox (staging), feitos nesta etapa

| Teste | Resultado |
|---|---|
| Fim da promoção Premium (relógio de teste) | Faturas de R$ 29,90 nos meses 1 a 3, depois R$ 39,90 nos meses 4 a 6; renovações automáticas pagas. Cupom: R$ 10 por 3 meses. |
| Troca agendada anual → mensal (relógio de teste) | R$ 149,90 no anual; na renovação passa para R$ 19,90 mensal |
| Renovação mensal (stg11) | R$ 19,90; o app estendeu o período |
| Renovação anual (stg01) | R$ 199,90; Premium mantido |
| Renovação recusada (cartão 0341) | `past_due`; o app suspendeu os benefícios (franquia gratuita) e mostrou "Pagamento em atraso" |
| Recuperação | Cartão trocado e fatura paga: benefícios restaurados |
| Cobrança duplicada | Novo checkout (cartão ou Pix) para assinante ativo: 409 |
| Disputa | Registrada no app e associada ao cliente; acesso e dinheiro não foram alterados automaticamente |
| Reembolso manual | R$ 19,90 estornado; sem efeito automático no acesso |

Aprovados antes, na validação comercial e não repetidos:
- os 4 planos por cartão e Pix;
- consentimento da promoção;
- cartão recusado no Checkout;
- upgrade proporcional;
- downgrade e mensal ↔ anual;
- cancelamento e retomada;
- franquias;
- webhooks forjados ou com assinatura inválida recusados;
- IA real nos 12 idiomas.

### 2.3 Produção, após o deploy, sem cobrança
- **Páginas públicas:** `/`, `/health`, `/instalar`, `/termos` e `/privacidade` respondem 200. As páginas que exigem login redirecionam para a tela de entrada.
- **Planos exibidos:** Plus R$ 19,90 / R$ 149,90; Premium R$ 29,90 nos 3 primeiros ciclos, depois R$ 39,90; Premium anual R$ 199,90; Pix R$ 39,90 por 30 dias. Não aparece o aviso "Modo de teste".
- **Conta temporária de teste:** cadastro, login, saída, senha errada (401) e exclusão funcionaram; depois da exclusão o login é recusado. A conta foi apagada.
- **Segurança:**
  - webhook live forjado → 400;
  - rota de webhook do Sandbox não existe em produção (404);
  - rotas admin no domínio público → 404;
  - página de login do admin no domínio administrativo → 200.
- **Instalador:** os 19 arquivos do PWA servidos são idênticos aos do repositório. Nenhum arquivo do instalador mudou desde a versão aprovada.
- **Configuração de produção** (conferida no Railway, sem exibir valores):
  - Stripe live restrita (`rk_live`), webhook live e Portal live;
  - nenhuma credencial de teste;
  - e-mail verificado obrigatório;
  - Resend com remetente próprio e Gemini configurados;
  - volume montado em `/data`.
  - O script de inicialização recusa chaves de teste em produção.

## 3. Proteção dos dados existentes
- A publicação só adiciona a tabela `card_invoices` (`CREATE TABLE IF NOT EXISTS`). Nenhum dado existente é alterado ou removido.
- Na inicialização, o app verificou o banco, os uploads e o índice botânico do volume, e subiu sem erro.

## 4. Limpeza
- **Removidos:** os relógios de teste criados nesta etapa (com seus clientes e assinaturas de teste) e os hosts temporários do Checkout e do hCaptcha na rede do ambiente de desenvolvimento.
- **Mantidas:** as contas stg do staging, como dados exclusivamente de teste do ambiente de homologação.
- **Perfil admin temporário:** não foi concedido à stg07, então não há nada a revogar.

## 5. Limitações restantes (não bloqueantes)
1. **Conteúdo do backup não restaurado em teste.** Restaurar num serviço novo subiria uma segunda cópia do app com chaves live e o banco real. Ela poderia enviar e-mails e agir no Stripe live, por isso não foi feito. O snapshot está completo (mesmo tamanho do volume), travado, e há dois anteriores.
2. **Painel administrativo não conferido visualmente.** No staging, a stg07 não tem perfil admin; em produção, o login exige o código enviado ao seu e-mail. O cálculo do painel é coberto por testes automatizados, e o painel de produção responde.
3. **Vencimento do Pix e webhook duplicado:** cobertos só por testes automatizados.
4. **No staging, quem está com pagamento em atraso não vê o botão do Portal.** É uma regra exclusiva do Sandbox; em produção o botão aparece.
5. **Pendências já classificadas como não bloqueantes:** CSP, tradução retroativa de fichas antigas, revisão por falantes nativos, precisão botânica e imagem da Salvia na biblioteca.

## 6. Ações que só você pode fazer
- Remover dos segredos de rede do ambiente de desenvolvimento:
  - a chave Stripe Sandbox (`rk_test_…HviM`);
  - o token Railway de produção ("Railway produção pacific-peace").
  - O app não usa nenhum dos dois. Antes de revogar a chave Sandbox no Stripe, confirme que o staging usa outra chave.
- Opcional: entrar no painel de produção e conferir receitas e assinaturas.
