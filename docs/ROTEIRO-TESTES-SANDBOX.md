# Roteiro de testes reais no Stripe Sandbox (staging)

Nenhum dinheiro real circula: o staging só aceita chaves `sk_test_`/`rk_test_`
e recusa o modo live. Este roteiro consolida `PIX-STRIPE-STAGING.md`,
`PREMIUM-PROMO-STRIPE.md`, `TROCA-DE-PLANOS-STAGING.md` e
`PLANOS-E-USO-JUSTO.md` numa ordem única de execução.

## Valores esperados (não mudam)

| Plano | Cartão (recorrente) | Pix (pré-pago) | Franquia de IA |
|---|---|---|---|
| Gratuito | — | — | 3 por mês |
| Plus Mensal | R$ 19,90/mês | R$ 19,90 por 30 dias | 50 por mês |
| Plus Anual | R$ 149,90/ano | R$ 149,90 por 12 meses | 50 por mês |
| Premium Mensal | R$ 29,90 × 3 meses, depois R$ 39,90 (só nova assinatura) | R$ 39,90 por 30 dias, sem cupom | Sem teto, com uso justo |
| Premium Anual | R$ 199,90/ano | R$ 199,90 por 12 meses | Sem teto, com uso justo |

## Preparação (uma vez)

1. O código candidato está no staging (`claude/candidato-staging`).
2. O e-mail de verificação funciona: `python -m scripts.email_check` com `"ok": true`.
3. `python -m scripts.payment_diagnostics` mostra `stripe_ready: true` e `pix.issues: []`.
4. Promoção configurada conforme `PREMIUM-PROMO-STRIPE.md`: preço de R$ 39,90,
   cupom de R$ 10 por 3 meses e `PLANET_STRIPE_PREMIUM_INTRO_COUPON`.
5. Customer Portal de teste com troca de plano **desabilitada** e
   `PLANET_STRIPE_TEST_PORTAL_CONFIGURATION`.
6. Webhook de teste com os eventos de `PIX-STRIPE-STAGING.md`, mais
   `customer.subscription.updated`, `invoice.paid` e `invoice.payment_failed`.
7. **Para testar renovação:** `PLANET_STRIPE_TEST_CLOCKS=1` no staging. Clientes
   novos ganham um relógio de teste próprio. Para avançar o tempo:
   **Stripe → Billing → Test clocks → (relógio "PLANET-IA <conta>") → Advance time**.
   Se a chave for restrita (`rk_test_`), ela precisa de **Test clocks: Write**.
   Só vale para clientes criados depois de ligar a variável.

**Contas de teste:** use apelidos com `+` do mesmo Gmail (`voce+t01@gmail.com`,
`voce+t02@gmail.com`…). Cada um vira uma conta separada e os códigos chegam na
mesma caixa.

**Cartões de teste** (validade futura qualquer, CVC qualquer):

| Cartão | Uso |
|---|---|
| `4242 4242 4242 4242` | Aprovado |
| `4000 0007 6000 0002` | Aprovado, cartão brasileiro |
| `4000 0025 0000 3155` | Exige autenticação 3D Secure |
| `4000 0000 0000 9995` | Recusado (saldo insuficiente) |
| `4000 0000 0000 0341` | Recusado já no Checkout (validado no staging em 10/12/2026). Para a falha de renovação, assine com `4242…` e depois, no Dashboard (Clientes → cliente → Formas de pagamento), adicione `…0341` e defina como padrão |

**Pix de teste:** na página da Stripe, **Simular digitalização** e depois
autorizar ou deixar pendente.

## Casos

Marque cada caso como OK ou anote o que divergiu.

### A. Cadastro e franquia gratuita

| # | Passos | Esperado |
|---|---|---|
| A1 | Cadastre `+t01`, confirme o código do e-mail | Conta ativa; 3 consultas gratuitas |
| A2 | Faça 3 identificações; tente a 4ª | 4ª bloqueada com indicação dos planos |

### B. Cartão: uma contratação por plano

| # | Conta | Passos | Esperado |
|---|---|---|---|
| B1 | `+t01` (A2 esgotada) | Plus Mensal, `4242…` | R$ 19,90; 50 consultas disponíveis; histórico gratuito preservado |
| B2 | `+t02` | Plus Anual, `4000 0007 6000 0002` | R$ 149,90; 50/mês |
| B3 | `+t03` | Premium Mensal, `4242…` | Fatura de R$ 29,90 com desconto de R$ 10; Link ausente no Checkout |
| B4 | `+t04` | Premium Anual, `4000 0025 0000 3155` (autorize o 3DS) | R$ 199,90; sem cupom |
| B5 | `+t05` | Plus Mensal, `4000 0000 0000 9995` | Recusa; conta continua Gratuita; nova tentativa possível |

### C. Pix: uma compra por plano

| # | Conta | Passos | Esperado |
|---|---|---|---|
| C1 | `+t06` | Plus Mensal por Pix; deixe **pendente** | R$ 19,90; franquia ainda Gratuita; cartão e outro Pix bloqueados |
| C2 | `+t06` | Autorize o Pix de C1 | Plus liberado; vencimento em 30 dias; e-mail de confirmação |
| C3 | `+t07` | Plus Anual por Pix, autorize | R$ 149,90; vencimento na mesma data, 12 meses depois |
| C4 | `+t08` | Premium Mensal por Pix, autorize | R$ 39,90, **sem** cupom |
| C5 | `+t09` | Premium Anual por Pix, autorize | R$ 199,90 |
| C6 | `+t03` (Premium por cartão) | Abra `/assinatura` | Pix não aparece para quem assina por cartão |

### D. Troca de plano (cartão)

| # | Conta | Passos | Esperado |
|---|---|---|---|
| D1 | `+t01` (Plus Mensal) | Trocar para Premium Mensal | Prévia proporcional; cobrança imediata; Premium após confirmação |
| D2 | `+t02` (Plus Anual) | Trocar para Plus Mensal | Agendada para a renovação; botão para desfazer |
| D3 | `+t02` | Desfazer D2 | Volta ao Plus Anual sem cobrança |
| D4 | `+t04` (Premium Anual) | Trocar para Plus Anual | Downgrade agendado para a renovação |
| D5 | `+t11` | Assine Plus Mensal com `4242…`, defina `…0341` como padrão no Dashboard e troque para Premium | Upgrade recusado; plano anterior mantido |

### E. Renovação e fim da promoção (relógio de teste)

Só para contas criadas com `PLANET_STRIPE_TEST_CLOCKS=1`.

| # | Conta | Passos | Esperado |
|---|---|---|---|
| E1 | `+t03` (Premium Mensal promo) | Avance 1 mês, depois mais 1, depois mais 1 | 2ª e 3ª faturas de R$ 29,90; acesso contínuo |
| E2 | `+t03` | Avance mais 1 mês | 4ª fatura de R$ 39,90 |
| E3 | `+t01` (Plus Mensal) | Avance 1 mês | Renovação de R$ 19,90; franquia de 50 renovada na virada do mês (00:00 UTC) |
| E4 | `+t11` (`…0341` como padrão, ver acima) | Avance 1 mês | Fatura recusada; assinatura `past_due` e acesso pago suspenso (volta à franquia gratuita). Troque o cartão no Portal para `4242…` e pague a fatura: acesso restaurado |
| E5 | `+t02` (troca agendada em D2, refeita) | Avance até a renovação | Plano novo na data; primeira fatura com o valor novo |

**Pix não renova sozinho:** é pré-pago. A renovação aparece nos últimos 7 dias,
e a nova compra fica disponível quando o acesso vence. A passagem do tempo do
Pix é coberta pelos testes automatizados (`test_subscription_renewal.py`).

### F. Cancelamento e recontratação

| # | Conta | Passos | Esperado |
|---|---|---|---|
| F1 | `+t01` | Portal → Cancelar | Cancelamento no fim do ciclo; acesso até a data |
| F2 | `+t01` | Reativar antes do fim | Assinatura mantida com a mesma data-base |
| F3 | `+t03` | Cancele antes do 4º ciclo e avance até o fim | Acesso termina; conta volta ao Gratuito |
| F4 | `+t03` | Contrate Premium Mensal de novo | Promoção aplicada de novo (nova assinatura) |

### G. Robustez e reembolso

| # | Passos | Esperado |
|---|---|---|
| G1 | `+t12`: abra o Checkout de cartão, feche, escolha Pix | Sessão de cartão expirada na Stripe; uma única sessão pagável |
| G2 | Stripe → Webhooks → reenvie um `invoice.paid` já entregue | Sem ativação ou cobrança duplicada |
| G3 | Painel comercial → reembolse integralmente o Pix de C4 | Acesso Premium removido; registro na auditoria |
| G4 | Painel comercial → Diagnóstico do Pix | Sem pendências; quatro valores conferem |

## Ao terminar

Envie a lista de casos com OK ou a divergência. Nenhuma configuração live é
necessária ou alterada por este roteiro.
