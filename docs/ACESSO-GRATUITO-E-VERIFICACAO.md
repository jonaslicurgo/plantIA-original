# Acesso gratuito imediato e verificação antes do pagamento

Vale quando `PLANET_REQUIRE_VERIFIED_EMAIL=1` (staging e produção). Com `0`,
nada é exigido, como antes.

| Situação | Comportamento |
|---|---|
| Cadastro por e-mail e senha | Conta criada e sessão aberta na hora, no plano Gratuito. O código de confirmação sai em segundo plano; a página oferece "Confirmar agora" ou "Continuar no plano gratuito". |
| Cadastro pelo Google | Igual a antes: acesso imediato, e-mail já confirmado pelo Google. |
| Login de conta não confirmada | Permitido, sem novo envio de código. |
| Contratar plano (cartão ou Pix), retomar pagamento, trocar de plano | Exige e-mail confirmado. Sem confirmação: redireciona para `/conta/verificar?motivo=compra` (API: 403). A página de assinatura mostra o aviso e esconde os botões de pagamento. |
| Cancelar, desfazer troca agendada, renovação, Portal | Livres, para não prender quem já assina. |
| Suporte (abrir chamado e responder) | Exige e-mail confirmado, porque as respostas vão por e-mail. |
| Recuperação de senha | Inalterada. |
| Confirmar depois | `/conta/verificar` (e-mail preenchido) e "Reenviar código" continuam disponíveis; Privacidade mostra o estado. |
| Cadastrar de novo um e-mail existente | Com a senha certa, entra; com outra senha, informa que o e-mail já tem conta. |

## Proteção da franquia gratuita

| Regra | Limite |
|---|---|
| Cadastros por endereço público | 5 por hora e 20 por dia |
| Cadastros no serviço inteiro | 300 por hora |
| IA gratuita de contas **não confirmadas**, por endereço | 6 consultas por dia, somadas entre as contas |
| IA gratuita de contas não confirmadas, no serviço inteiro | 60 por hora |

Confirmar o e-mail remove os dois limites de IA. Assinantes e contas confirmadas
não são afetados. Consultas recusadas por esses limites não gastam a franquia
da conta. A franquia mensal (3 no Gratuito) e os limites anteriores continuam.

## Endereço do visitante

O app usa o último endereço público de `X-Forwarded-For` quando a conexão vem
de um endereço privado (o proxy da plataforma). Os limites por endereço só se
aplicam a endereços públicos; se o endereço real não aparecer, valem só os
limites do serviço. O log mostra uma vez por processo, sem o endereço:

- `PLANET-IA client address source=forwarded_public`: esperado no Railway.
- `source=private_without_public_forwarded` ou `peer_unknown`: o proxy não
  repassa o visitante; os limites por endereço ficam inativos. Avise o
  desenvolvimento.
