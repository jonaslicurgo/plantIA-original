# Roteiro simplificado: Resend, Stripe e D-U-N-S

Cada etapa diz quem faz. "Você" é o titular das contas; nenhuma etapa exige
mudança de código.

## 1. Resend (e-mail de verificação)

O código já está pronto e testado. O e-mail só chega a qualquer destinatário
depois que o domínio de envio é verificado.

| # | Quem | Etapa |
|---|---|---|
| 1 | Você | No Resend, **Domains → Add domain**. Use um subdomínio, ex.: `mail.SEU_DOMINIO`. |
| 2 | Você | No provedor de DNS, crie os registros que o Resend mostrar: MX e TXT (SPF) de retorno e TXT DKIM (`resend._domainkey`). Recomendado: TXT DMARC `_dmarc` com `v=DMARC1; p=none;`. |
| 3 | Você | Aguarde o status **Verified** (minutos a algumas horas). |
| 4 | Você | Crie uma API key com permissão **Sending access** restrita a esse domínio. |
| 5 | Você | No Railway (staging primeiro), defina `PLANET_RESEND_API_KEY`, `PLANET_RESEND_FROM="PLANET-IA <verificacao@mail.SEU_DOMINIO>"` e `PLANET_PUBLIC_ORIGIN`. |
| 6 | Você | Rode `python -m scripts.payment_diagnostics` no serviço. Em `email`: `configured: true`, `missing: []`, `resend_test_sender: false`. |
| 7 | Você | Cadastre um e-mail que não seja o da conta Resend e confira a chegada. Nos logs: `PLANET-IA verification outcome=provider_accepted`. |

Enquanto o remetente for `onboarding@resend.dev`, o Resend só entrega ao e-mail
do dono da conta Resend. O log mostra então `outcome=test_sender_recipient_restricted`.

**Plano:** o gratuito (3.000 e-mails/mês, 100/dia) basta para o lançamento.
Passe para o pago quando os cadastros diários se aproximarem de 100. Confira os
limites atuais no site do Resend.

## 2. Stripe (cartão e Pix)

O código separa teste e produção. A produção só cobra com chaves `live` **e**
interruptores explícitos.

### Etapa A: homologação em Sandbox (staging), sem dinheiro real

| # | Quem | Etapa |
|---|---|---|
| 1 | Você | No Stripe em modo de teste, ative Pix em **Settings → Payment methods**. |
| 2 | Você | No staging: `PLANET_STRIPE_MODE=test`, `PLANET_DEPLOYMENT=staging`, `PLANET_STRIPE_TEST_KEY` (`sk_test_`/`rk_test_`), `PLANET_STRIPE_TEST_WEBHOOK_SECRET` (`whsec_`). |
| 3 | Você | Rode `python -m scripts.payment_diagnostics`; `pix.issues` deve vir vazio. |
| 4 | Você | Siga `docs/HOMOLOGACAO-COMERCIAL-INTEGRADA.md` com cartões e Pix de teste: assinatura, troca de plano, cancelamento e reembolso. |

### Etapa B: ativação da conta live (só quando decidir lançar)

| # | Quem | Etapa |
|---|---|---|
| 1 | Você | Ative a conta Stripe: CNPJ ou CPF, conta bancária, documentos e site com política de reembolso (`/cancelamento-e-reembolso`) e termos (`/termos`) públicos. |
| 2 | Você | Solicite e aguarde a liberação do Pix na conta live. A Stripe analisa elegibilidade. |
| 3 | Você | Crie a chave restrita live e o webhook live apontando para a produção. |
| 4 | Você | Produção: `PLANET_STRIPE_MODE=live`, `PLANET_DEPLOYMENT=production`, `PLANET_STRIPE_LIVE_KEY`, `PLANET_STRIPE_LIVE_WEBHOOK_SECRET`. |
| 5 | Você | Ligue os interruptores **um de cada vez**: `PLANET_STRIPE_LIVE_ENABLED=1` (cartão), depois `PLANET_PIX_LIVE_ENABLED=1` (Pix), depois `PLANET_REFUNDS_LIVE_ENABLED=1` (reembolsos). |
| 6 | Você | Uma compra real de menor valor, com reembolso em seguida, para validar o fluxo. |

Os preços e os planos são criados pelo próprio app a partir da tabela atual.
Nenhum valor muda na ativação.

## 3. D-U-N-S (conta de organização na Apple e na Google Play)

Só é necessário se as lojas forem publicadas em nome de uma **empresa** (CNPJ).
Como pessoa física não precisa, mas o nome do vendedor exibido será o seu nome
pessoal.

| # | Quem | Etapa |
|---|---|---|
| 1 | Você | Consulte se o CNPJ já tem número na ferramenta de busca D-U-N-S da Apple (developer.apple.com, seção de inscrição de organizações). |
| 2 | Você | Se não tiver, solicite pela mesma ferramenta. É **gratuito**; no Brasil, a Dun & Bradstreet pode contatar para validação. Prazo típico: até cerca de 30 dias. |
| 3 | Você | Confirme que a razão social e o endereço no D-U-N-S são idênticos aos do CNPJ. Divergências travam a Apple. |
| 4 | Você | Use o mesmo número na Google Play (conta de organização) e na Apple Developer (organização). |
| 5 | Você | Site com domínio próprio e e-mail no domínio. A Apple verifica o site da organização. |

## Ordem sugerida

1. **Resend:** domínio e DNS. Destrava os cadastros, que hoje não recebem código.
2. **D-U-N-S:** pedido feito já, porque é o item mais demorado e corre em paralelo.
3. **Stripe Sandbox:** homologação no staging.
4. Conta Google Play, depois teste fechado de 14 dias (`docs/GOOGLE-PLAY-FICHA.md`).
5. Stripe live e lançamento web.
6. Conta Apple e iOS (`docs/IOS-ESTUDO.md`).
