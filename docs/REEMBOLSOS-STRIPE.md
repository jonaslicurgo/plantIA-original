# Reembolsos automáticos no Sandbox

O cliente autenticado abre um pedido financeiro em `/suporte` com motivo e referência interna da fatura Stripe (`in_…`). O protocolo, o status e o valor conciliado aparecem no atendimento. A fila administrativa mostra o estado financeiro e mantém auditoria de transições. Casos excepcionais seguem para atendimento humano. Os encargos e as regras de cancelamento comum permanecem como antes.

O worker só executa em modo Stripe de teste com `PLANET_REFUNDS_SANDBOX_ENABLED=1`. Sem essa variável, pedidos ficam registrados e o worker não chama o provedor. A automação de arrependimento precisa ainda de `PLANET_REFUND_POLICIES`, um objeto JSON por país de faturamento, com os campos `days`, `currency` (código minúsculo) e `approval` (referência da regra aprovada). Não há prazos pré-cadastrados. Antes de configurar uma regra, valide juridicamente se o país de faturamento e os demais sinais do fluxo bastam para identificar aquele mercado. A regra automática se limita à contratação inicial elegível, com pagamento integral confirmado e assinatura sem alterações pendentes. Outros pedidos vão para análise.

Cobrança duplicada significa duas capturas distintas de valor integral na mesma fatura do mesmo cliente. A automação devolve a segunda cobrança e mantém a primeira e a assinatura. Cobranças de faturas distintas, disputas e pagamentos parciais exigem revisão. O arrependimento elegível reembolsa o pagamento integral e cancela a assinatura somente após confirmação da Stripe, sem itens proporcionais ou nova fatura. Os eventos existentes reconciliam o acesso. O fluxo não utiliza IA.

## Permissões e eventos

- **Charges and Refunds (Cobranças e reembolsos) — Escrever**. Se o painel separar as permissões, **Refunds — Escrever** e **Charges — Leitura**. A cobrança capturada é verificada pela expansão de `latest_charge`.
- **Payment Intents (Intenções de pagamento) — Leitura**.
- **Invoices (Faturas) — Leitura**, já usada pela troca de plano. Se houver permissão separada de **Invoice Payments — Leitura**, habilite-a para `/invoice_payments` e valide no Sandbox.
- **Subscriptions (Assinaturas) — Escrever**, já usada pela gestão de planos.
- Acrescente **`refund.created`, `refund.updated` e `refund.failed`** ao destino Snapshot de teste. Preserve os eventos existentes de fatura e assinatura. O webhook sinaliza a fila, e a reconciliação consulta a Stripe diretamente.

## Operação e liberação

A fila SQLite persiste tentativas, lease de processamento, reserva única por pagamento e chave Stripe idempotente. O worker reprocessa apenas dentro do prazo máximo de 20 horas, anterior à janela mínima documentada da Stripe para reter chaves. Em casos inconclusivos no fim do prazo, confira o objeto na Stripe antes de uma ação humana. A caixa operacional já configurada recebe os e-mails pela fila de suporte, sem dados financeiros sensíveis no texto.

Homologue pagamentos a partir de fixtures reais do Sandbox, reembolso pendente, disputa, retorno de evento, falha após a Stripe aceitar o pedido e cancelamento com webhook. Confirme a política por mercado, capacidade e recuperação da fila sob carga antes de liberar para mais de 100 mil assinantes. O intervalo atual favorece baixo volume e o SQLite mantém escrita única. Evolução para múltiplos workers exige medir latência, cotas e contenção antes de alterar o armazenamento. A ativação live fica bloqueada neste código.
