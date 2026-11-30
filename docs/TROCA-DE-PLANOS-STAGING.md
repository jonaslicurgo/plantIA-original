# Troca de planos no staging

A troca usa a assinatura Stripe existente. O Checkout de primeira contratação mantém a promoção do Premium Mensal brasileiro. A troca por quem já assina usa o preço-base informado na prévia.

- Plus para Premium e mensal para anual podem gerar cobrança imediata com crédito proporcional calculado pela Stripe. Quando as regras coincidem, a mudança anual para mensal e o downgrade de categoria prevalecem como alterações na renovação.
- A confirmação revalida a prévia. Atualizações imediatas com pagamento pendente só liberam o plano novo depois da confirmação da Stripe.
- Alterações para a próxima renovação usam um Subscription Schedule, que pode ser desfeito na página até a data efetiva. Sessões e agendamentos administrados por outra integração precisam de revisão antes da troca.

## Configuração no Sandbox

Use o modo `test`, os quatro preços recorrentes existentes e um cliente de teste com meio de pagamento aceito pelo fluxo Stripe de atualizações pendentes. A chave que já integra o serviço precisa conseguir consultar preços e assinaturas, atualizar assinaturas, criar prévias de faturas e criar, consultar, atualizar e liberar Subscription Schedules. Em chaves restritas, conceda somente os acessos necessários no Sandbox.

Mantenha habilitados no webhook de teste `customer.subscription.updated`, `invoice.paid` e `invoice.payment_failed`. Mantenha a troca de planos desabilitada no Customer Portal para que a prévia e a confirmação continuem sendo aplicadas pelo PLANET-IA.

Homologue cada direção de troca com pagamento aceito e recusado. Para uma alteração agendada, valide o desfazimento antes do vencimento e avance um relógio de teste até a renovação para conferir o plano e a primeira fatura. Verifique imposto, saldo, desconto pré-existente, data-base e a política de créditos antes de qualquer habilitação em produção.
