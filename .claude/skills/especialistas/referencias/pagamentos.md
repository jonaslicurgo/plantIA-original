# Integrações de pagamentos
- Nunca alterar preços, promoções, planos ou meios de pagamento sem autorização expressa.
- Testes só em modo de teste/Sandbox; chaves de produção nunca em código ou memória.
- Webhooks: validar assinatura, idempotência por ID de evento, tolerância a reentrega e ordem fora de sequência.
- Reembolsos e cancelamentos conforme a política do projeto; registrar decisões.
- Textos ao cliente podem exigir termos neutros ("processador de pagamentos").
