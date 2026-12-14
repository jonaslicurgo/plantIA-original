# PLANET-IA — regras próprias (complementam a referência universal 'pagamentos.md' da central)
- Proibido alterar preços, promoções, planos ou meios de pagamento sem autorização expressa.
- Testes de pagamento só em Sandbox/modo de teste. Roteiros: `docs/ROTEIRO-TESTES-SANDBOX.md`, `docs/PIX-STRIPE-STAGING.md`, `docs/REEMBOLSOS-STRIPE.md`.
- Testes relacionados: `test_launch_payments test_pix test_refunds test_plan_changes test_subscription_renewal test_stripe_modes test_commercial_plans`.
- Cancelamento: sem reembolso automático; acesso até o fim do período pago; reembolso analisado individualmente.
- Textos ao cliente dizem "processador de pagamentos".
