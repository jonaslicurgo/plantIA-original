# Pix pré-pago (Sandbox e produção)

Use o serviço de staging com `PLANET_DEPLOYMENT=staging`, `PLANET_STRIPE_MODE=test` e a configuração Stripe de teste existente. O Pix precisa estar habilitado no mesmo Sandbox. Em teste, o código restringe a opção a staging. Em produção, o Pix exige `PLANET_STRIPE_MODE=live`, `PLANET_STRIPE_LIVE_ENABLED=1` e a chave própria `PLANET_PIX_LIVE_ENABLED=1`, que fica desligada até autorização específica. As ofertas são brasileiras, em BRL. Os IDs recorrentes e o cupom atual continuam vinculados somente ao Checkout por cartão. O Pix usa preços avulsos da sessão e não precisa de quatro novos Price IDs.

No destino Sandbox existente em `/api/stripe/webhook`, mantenha os eventos atuais e acrescente `checkout.session.completed`, `checkout.session.async_payment_succeeded`, `checkout.session.async_payment_failed`, `checkout.session.expired` e `charge.refunded`. Para chave restrita, o fluxo usa Customers (escrita), Subscriptions (leitura) e Checkout Sessions (escrita, que inclui leitura), com consulta ao PaymentIntent e à Charge da sessão. Garanta leitura em Payment Intents e Charges se a chave bloquear a expansão. O recebimento de um webhook não exige permissão Stripe para executar reembolsos.

## Homologação manual

1. Abra Assinatura com conta de staging sem assinatura ativa. Escolha Mensal ou Anual e clique em **Pagar com Pix** no plano desejado. Confira R$ 19,90, R$ 149,90, R$ 39,90 e R$ 199,90 nas quatro ofertas. Confira que o cartão segue no fluxo recorrente e mantém a promoção aplicável.
2. Na página hospedada pela Stripe, use os dados fictícios do Sandbox e **Simular digitalização**. Primeiro deixe o pagamento pendente e confirme que a franquia continua no plano anterior e que outro checkout não pode ser iniciado. Depois autorize e confira a liberação, a data de vencimento e a confirmação por e-mail. Confira os dados dos webhooks no Dashboard sem copiar os dados do cliente.
3. Com contas descartáveis, simule a expiração e o reembolso integral no Sandbox. Verifique o bloqueio de Pix para assinantes por cartão. Teste novamente após expirar o acesso Pix para confirmar que é possível renovar. No teste automatizado, simule a passagem do tempo para conferir o lembrete sete dias antes do vencimento.

O acesso mensal dura 30 dias e o anual termina na mesma data do calendário 12 meses depois, ajustada para o último dia do mês quando necessário. A confirmação usa a sessão Stripe atual e a cobrança Pix paga. O reembolso integral encerra o acesso associado. A renovação é uma nova compra após o vencimento, evitando períodos concorrentes. A data do acesso e os pedidos ficam registrados. Se uma cobrança confirmada encontrar outro acesso incompatível, o caso aparece como em análise e não cria outro plano ou reembolso. Os e-mails usam o Resend existente e o idioma selecionado no momento da compra.

## Regras adicionadas para o lançamento

- **Pagamento após o vencimento da reserva.** Um Pix confirmado depois que o pedido local expirou libera o acesso normalmente quando não há outro acesso ativo. Se houver, o pedido fica em análise.
- **Troca de oferta.** Escolher outro plano com um Pix ainda não emitido encerra a sessão anterior na Stripe e cria uma nova. Um código Pix já emitido não é substituído até expirar ou ser cancelado.
- **Renovação antecipada.** Nos últimos 7 dias do acesso, o cliente pode pagar o mesmo plano. O novo período começa no vencimento do atual e o lembrete por e-mail deixa de ser enviado.
- **Reembolso.** No painel comercial, o administrador reembolsa integralmente um Pix confirmado ou em análise, com confirmação explícita e chave idempotente. Pagamentos contestados ou já parcialmente reembolsados são recusados e devem ser tratados no Dashboard. O evento `charge.refunded` encerra o acesso.

## Quando o botão Pix não aparece

O botão **Pagar com Pix** só aparece quando todas as condições abaixo são verdadeiras. Nenhuma delas mudou entre `81cacb4` e `e020763`.

| Condição | Onde verificar |
|---|---|
| `PLANET_STRIPE_MODE=test` | Variáveis do serviço |
| `PLANET_DEPLOYMENT=staging` | Variáveis do serviço |
| `RAILWAY_ENVIRONMENT_NAME` igual a `staging` (definida pela Railway) | Ambiente do serviço |
| Chave `sk_test_…` ou `rk_test_…` em `PLANET_STRIPE_TEST_KEY` (ou `PLANET_STRIPE_KEY`) | Variáveis do serviço |
| Segredo `whsec_…` em `PLANET_STRIPE_TEST_WEBHOOK_SECRET` (ou `PLANET_STRIPE_WEBHOOK_SECRET`) | Variáveis do serviço |
| Mercado `BR` e preço BRL igual a 1990, 14990, 3990 ou 19990 | Painel comercial, preços |
| Plano habilitado nas regras comerciais | Painel comercial, configuração |
| Conta sem acesso ativo, sem Pix em análise e sem período Pix futuro já pago. Com Pix ativo, só a renovação do mesmo plano aparece nos últimos 7 dias. | Conta |

Diagnóstico sem expor valores secretos:

- Painel comercial: seção **Diagnóstico do Pix**, com as configurações pendentes e cada preço comparado ao valor do Pix.
- Página de assinatura: administradores e auditores veem as configurações pendentes quando o Pix está desligado. Clientes não veem.
- No serviço: `python -m scripts.payment_diagnostics [id_da_conta]`. Só lê o banco e nunca chama a Stripe.

Quando a Stripe não está pronta, o cartão aparece desativado com o motivo, mas o Pix some. Por isso o sintoma visível costuma ser apenas o Pix.
