# Relatório final consolidado — PLANET-IA (10/12/2026)

Escopo: missão final (financeiro, 12 idiomas, IA, painel administrativo, segurança e estabilidade, publicação).
Ambiente: tudo foi feito no staging (`claude/candidato-staging`) com o Stripe Sandbox e a IA real, além da suíte automatizada.

- A produção **não** foi alterada.
- Nenhuma cobrança real e nenhuma credencial live foram usadas.
- Nenhum dado de cliente saiu do ambiente.

## 1. Veredito

**Ainda não está pronto para publicar em produção.**

O código está estável: 247 testes automáticos passam, a migração foi validada em ida e volta, os pagamentos reais no Sandbox funcionaram e o deploy no staging está correto.

Faltam testes comerciais indispensáveis que dependem de ação humana no Dashboard do Stripe e no painel admin (seção 6):

- renovação automática;
- renovação recusada e recuperação;
- fim da promoção Premium no 4º mês;
- conferência do painel com os pagamentos reais.

Depois deles, e com sua autorização, a publicação segue o procedimento da seção 7.

## 2. Funcionalidades aprovadas (testes reais no staging)

| Área | Teste real | Resultado |
|---|---|---|
| Cartão: 4 planos | Plus mensal R$ 19,90; Plus anual R$ 149,90; Premium mensal promocional R$ 29,90 (depois R$ 39,90); Premium anual R$ 199,90 com 3DS | Aprovado: o webhook liberou o acesso, a franquia e os benefícios |
| Consentimento da promoção | Premium promocional sem aceite | Aprovado: 409, sem cobrança |
| Cartão recusado | Mensagem em pt-BR; a conta continua gratuita; nova tentativa com outro cartão funciona | Aprovado |
| Pix: 4 planos | Pendente: sem acesso e bloqueio de cartão ou outro Pix depois do QR. Autorizado: Plus mensal 30 dias, Plus anual 12 meses, Premium mensal R$ 39,90 (sem cupom), Premium anual | Aprovado |
| Pix | Trocar de cartão para Pix expira a sessão anterior; assinante de cartão não vê o Pix | Aprovado |
| Upgrade | Plus → Premium proporcional: cobrança de R$ 19,99, crédito de R$ 19,89, imediato | Aprovado |
| Downgrade e anual → mensal | Agendados para a renovação, com opção de desfazer | Aprovado |
| Mensal → anual | Cartão (R$ 160,02) e Pix (R$ 130,01) | Aprovado |
| Cancelamento e retomada | Exige confirmação; o acesso é mantido até o fim do período; a retomada funciona | Aprovado |
| Franquias | Gratuito: 3 consultas, a 4ª → 429 com a data no idioma; falhas da IA não consomem a cota | Aprovado |
| Webhooks | Sem assinatura → 400; assinatura inválida → 400; rota live no staging → 404; eventos repetidos ignorados por id; estado lido do Stripe (a ordem de entrega não importa) | Aprovado |
| Identificação, IA real | 12 idiomas, resposta no idioma escolhido, 4 a 12 s; 11/12 corretas | Aprovado, com a ressalva da seção 5 |
| Diagnóstico e assistente, IA real | pt-BR: excesso de água / estresse de raízes; en: possível cochonilha; ações no idioma | Aprovado |
| 12 idiomas | 1071 textos por idioma, nenhum faltando, vazio ou deixado em português; e-mails no idioma do cliente (verificação, recuperação, aviso de conta, suporte, Pix) | Aprovado |

## 3. Problemas encontrados e corrigidos nesta missão

1. **Receita de cartão superestimada no painel**
   - Causa: cada `invoice.paid` antigo era avaliado pelo preço atual da assinatura, ignorando a promoção, a cobrança proporcional e a moeda.
   - Correção: nova tabela `card_invoices` com o valor efetivamente cobrado em cada fatura, sem duplicar faturas reenviadas.
   - Os eventos anteriores à correção continuam como "estimado", separados.
2. **Moedas misturadas**
   - Causa: o preço local do Stripe (Adaptive Pricing) cobrou USD 3,58 e esse valor era somado como se fosse R$.
   - Correção: valores em outra moeda aparecem separados, "fora do total em R$", e a planilha XLSX ganhou a coluna "Moeda".
3. **E-mail do Pix com data técnica** (formato ISO)
   - Correção: a data agora segue o formato do idioma do cliente.
4. **IA confiante demais** (*Salvia officinalis* → *S. guaranitica* com confiança "alto")
   - O prompt agora exige descartar as espécies do mesmo gênero antes de declarar "alto" e listar sempre a espécie parecida mais provável.
   - Uma calibração no servidor limita o resultado a "médio" se houver uma rival "média" ou "alta".
   - O modelo foi preservado.
5. **Roteiro do Sandbox**
   - O cartão `…0341` é recusado já no Checkout.
   - Correção do roteiro: assinar com `4242…` e depois definir `…0341` como padrão no Dashboard.

Corrigidos antes, na auditoria de lançamento:

- caderno da planta reenviava o formulário ao recarregar (F1);
- data de renovação da franquia sem localização (F2).

## 4. Testes automatizados e integridade

- **Suíte completa:** 247 testes, todos OK (1 ignorado por depender de ambiente externo). Novos testes:
  - receita: promoção, proporcional, fatura reenviada, USD;
  - calibração de confiança;
  - regras do prompt.
- **Migração:** a mesma pasta de dados foi aberta com o código de produção (db82202), depois com o novo, depois de novo com o de produção (rollback).
  - Cadastro, página inicial e saúde funcionaram nos três passos.
  - `PRAGMA integrity_check` = ok.
  - Nenhum dado perdido.
  - A tabela nova é criada com `CREATE TABLE IF NOT EXISTS` e é ignorada pelo código antigo.
- **Idempotência:** a mesma fatura entregue duas vezes conta uma vez só (`INSERT OR IGNORE` pela id da fatura, mais deduplicação por id de evento).
- **Segurança** (auditoria de lançamento, reconfirmada pela suíte):
  - isolamento entre clientes (404);
  - CSRF (403);
  - XSS escapado;
  - uploads maliciosos recusados;
  - limite de tentativas de login;
  - 2FA no admin, sem vazamento de hash de senha.

## 5. Limitações não resolvidas

- **Identificação da Salvia:** mesmo com as regras novas, a foto de teste ainda sai como *S. guaranitica* ou *S. azurea* "alto" em 3 de 4 idiomas (em alemão: *S. pratensis* "médio"). A calibração só age quando o próprio modelo marca a rival como "média" ou "alta", e aqui ele marca como "baixa".
  - Essa foto é a imagem da própria biblioteca (`static/botany/salvia-officinalis.jpg`): uma imagem tratada, com flores azul-violeta intensas, atípicas da sálvia comum (flor lilás), o que induz o erro.
  - Recomendação: trocar essa imagem por uma foto real e representativa (decisão sua, pois mexe na biblioteca).
  - O modelo não foi trocado, conforme pedido.
- **Controle após a mudança do prompt:** *Calendula officinalis* (en) e *Kalanchoe blossfeldiana* (fr) foram identificadas corretamente com "alto", listando as rivais como "baixa". Não houve regressão nas plantas que puderam ser testadas.
- **IA instável:** o Gemini devolveu 503 temporários durante os testes; manjericão e alecrim não puderam ser retestados por isso. O app mostra a mensagem amigável e não cobra a consulta.
- **Produção não verificada daqui:** o domínio de produção não está liberado na rede desta sessão, e eu não ampliei o acesso.
- **Recomendação de CSP** (Content-Security-Policy) ainda em aberto.
- **Portal do cliente:** adicionar cartão no Portal do Stripe dentro desta sessão foi bloqueado pelo hCaptcha. É limitação do ambiente de teste, não do app.

## 6. Intervenções humanas indispensáveis (pedido único)

1. **Relógios de teste do Stripe** (Dashboard → Billing → Test clocks, no Sandbox). Confirme antes que `PLANET_STRIPE_TEST_CLOCKS=1` está no staging; os relógios se chamam "PLANET-IA <conta>".
   - Renovação: avance 1 mês na stg11 (Plus mensal) e 12 meses na stg02 (anual → mensal agendado).
   - Fim da promoção: avance a stg03 4 meses. Esperado: 2ª e 3ª faturas de R$ 29,90 e a 4ª de R$ 39,90.
   - Renovação recusada: na stg11, adicione `4000 0000 0000 0341` como forma padrão e avance 1 mês. Esperado: `past_due` e volta à franquia gratuita. Depois troque para `4242…` e pague a fatura: o acesso volta.
2. **Webhook duplicado:** no Dashboard → Workbench → Eventos, reenvie um `invoice.paid` já entregue. Esperado: nenhuma alteração de valores no painel.
3. **Painel admin no staging:**
   - Conceda temporariamente o papel de admin a `jonaslicurgopro+stg07@gmail.com` em admin-staging.
   - Compare o Financeiro com os pagamentos da seção 2, inclusive a linha em USD separada, e exporte o PDF e o XLSX.
   - Teste a aprovação manual do reembolso do Pix da stg08.
   - **Revogue o papel ao final.**
4. **Decisão comercial:** Adaptive Pricing (preço local para estrangeiros) está ligado no Stripe. Mantenha ou desligue; o painel já separa as moedas.
5. **Credenciais a revogar ou remover dos segredos de rede do ambiente:**
   - a chave Stripe de teste restrita (`…HviM`, já retirada do ambiente; revogue-a no Stripe);
   - a chave Stripe **live** restrita "Pix e webhooks";
   - o token Railway de **produção**;
   - os hosts do Stripe/hCaptcha adicionados à rede desta sessão.
   - Nenhuma credencial foi gravada em commits, relatórios ou logs.

## 7. Commit definitivo, staging, publicação e rollback

- **Desenvolvimento:** `planet-ia-desenvolvimento` em eb1bf11.
- **Staging:** `claude/candidato-staging` em 36eaf66, deploy com sucesso e verificado.
- **Produção:** main continua em db82202.
- **Restauração:** tags `backup/antes-auditoria-lancamento-dev` (db688c1) e `backup/antes-auditoria-lancamento-staging` (c34677c).
- **Publicação**, só com sua autorização, conforme `docs/PUBLICACAO-PRODUCAO.md`:
  1. Backup do SQLite com `.backup`, incluindo os arquivos WAL, e `integrity_check` na cópia.
  2. Merge do candidato no main e deploy.
  3. Smoke test: saúde, login, identificação, checkout e webhook live com assinatura.
  4. Confira no Railway de produção: `PLANET_STRIPE_TEST_CLOCKS` ausente, chaves live, segredo do webhook live, `PLANET_PUBLIC_ORIGIN` e o volume montado.
- **Rollback:** reimplante o deploy anterior no Railway mantendo o volume. A tabela nova é ignorada pelo código antigo (validado na seção 4). Restaure o backup só se houver corrupção.
