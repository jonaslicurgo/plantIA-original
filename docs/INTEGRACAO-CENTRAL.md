# Integração app PLANET-IA <-> Central de Vendas IA

Estado: **desenvolvida e testada em ambiente LOCAL; NÃO publicada, NÃO ligada em produção** (branch local `integracao-central`, nunca enviado).
Módulo: `plantia/central_bridge.py`. Desligado por padrão e inerte sem as variáveis abaixo.

## Ligar / desligar (reversão)
| Variável | Para quê |
|---|---|
| `PLANET_CENTRAL_URL` | endereço da Central |
| `PLANET_CENTRAL_SECRET` | segredo HMAC dos eventos (gerado na Central: `POST /affiliate-program/event-secret`) |
| `PLANET_CENTRAL_BUSINESS_ID` | negócio na Central (isolamento multiempresa) |
| `PLANET_CENTRAL_TOKEN` (opcional) | token de **operador** da Central: habilita indicação, recuperação de carrinho e painel. Sem ele só os eventos de afiliados (HMAC) saem. A sessão da Central dura 14 dias: criar um usuário operador dedicado e renovar (pendência). |

`PLANET_CENTRAL_SEND_EMAIL=1` (opcional, DESLIGADO por padrão): inclui o e-mail no campo `attribution.email` do evento assinado de cadastro, só para a Central checar autoindicação (ela normaliza e não grava, versão `cdd910b`). Decisão do proprietário: como e-mail é dado pessoal, o padrão continua sem enviá-lo.

Reverter: remover as variáveis (ponte inerte). Opcional: `DROP TABLE central_outbox`.

## O que o app envia (e o que NUNCA envia)
- Nunca: e-mail, nome, IP, user agent, id interno da conta. Só `a_<HMAC>` (pseudônimo da conta), código `ref`, UTM de conteúdo, valores e planos.
- Indicação: a Central exige um e-mail; enviamos `a_xxx@pseudonimo.invalid`. Consequência consciente: a Central não detecta autoindicação por e-mail (só por conta/dispositivo).
- Clique: `deviceId` é um HMAC de IP+UA calculado no app; IP/UA não saem.
- Sem nova caixa de consentimento. Recuperação de carrinho: a Central só agenda lembretes com consentimento registrado na página de preferências; sem ele fica em modo "somente no aplicativo".

## Ganchos (mínimos) e eventos
| Momento no app | Arquivo | Evento na Central |
|---|---|---|
| visita com `?ref=` (afiliado) | `origin.py` (middleware existente) | `affiliates/click` (HMAC) |
| cadastro (origem do formulário `?ref=&utm_*`) | `api/auth.py` | `signup` + atribuição; `ref=u-...` -> `referrals/register`; métrica `cadastro` com conteúdo |
| checkout iniciado | `services/stripe_billing.py` | `comm/checkouts` + métrica `checkout_iniciado` |
| webhook `invoice.paid` (1ª) | `api/commercial.py` (após sucesso do handler) | `subscription_started`, `invoice_paid` (id `inv:<fatura>`), `referrals/event first_paid`, `comm/checkouts/paid`, métrica `assinatura` |
| `invoice.paid` (renovação) | idem | `invoice_paid` (a Central não gera 2ª comissão) |
| `customer.subscription.updated` (cancelar no fim do período) / `deleted` | idem | `subscription_canceled` + métrica `cancelamento` |
| `charge.refunded` **total** | idem | `refund_issued` (ref. `inv:<fatura>`) -> comissão revertida. Reembolso parcial NÃO reverte (análise humana) |
| `charge.dispute.created` / `closed` (perdida) | idem | `chargeback_opened` (retém) / `chargeback_lost` (reverte) |

Todo payload é montado na seção "CONTRATOS" de `central_bridge.py` (um lugar só para ajustar se a Central mudar).

## Robustez
Fila persistente SQLite (`central_outbox`), thread própria, timeout de 4 s, reenvio exponencial (30 s a 12 h, 8 tentativas), 4xx = descarta ("dead", registrado), idempotência pelo id do evento (INSERT OR IGNORE local + deduplicação por id externo na Central), ordem por conta preservada (cadastro -> pagamento -> reembolso). Toda função pública engole erros: com a Central parada o cadastro respondeu 303 em 0,2 s.

## Testes
- Unitário (servidor falso): `python -m unittest discover -s tests -p "test_central_bridge.py"` -> 10 testes.
- Integrado LOCAL: `python3 scripts/e2e_central_local.py` (Postgres local `cv_bridge` recriado, Central e app reais em portas livres, processador de pagamentos FALSO, webhooks assinados localmente com segredo de teste, nenhum serviço externo). Reexecutado contra a Central `cdd910b` (correções de segurança unidas) sem mudar contratos: **26/26 verificações OK**:

- OK: Central sobe (porta 49239, banco cv_bridge)
- OK: Afiliado aprovado, código eqmzr8bh; regra 30%; trava de pagamento desligada
- OK: Aplicativo local sobe com a ponte ligada
- OK: Visita com ?ref= responde 200
- OK: Clique chega à Central (click_events=1)
- OK: Cadastro conclui (303) e o formulário carregou a origem
- OK: Atribuição do cadastro ao afiliado criada na Central (conta pseudonimizada)
- OK: Checkout iniciado (redireciona ao processador falso)
- OK: Checkout iniciado vira evento na Central (comm checkout_sessions, só em-app: sem consentimento)
- OK: Webhook do processador (assinado localmente) aceito pelo app
- OK: Comissão 30% sobre a 1ª assinatura criada como PENDENTE (1990 -> 597)
- OK: Pagamento de comissões continua desligado (nenhum lote/pago)
- OK: Reentrega do mesmo webhook não duplica comissão nem eventos
- OK: Renovação vira evento invoice_paid e NÃO gera 2ª comissão (só a 1ª assinatura)
- OK: Cancelamento vira evento subscription_canceled
- OK: Reembolso reverte a comissão (status reversed + lançamento negativo no livro)
- OK: 2ª conta: nova comissão pendente
- OK: Contestação aberta retém a comissão (held)
- OK: Contestação perdida (chargeback_lost) reverte a comissão
- OK: Cadastro com ?ref=u-CODIGO registra a indicação na Central (pseudônimo, sem e-mail real)
- OK: 1ª cobrança do indicado gera recompensas em pending_owner (nada concedido sem aprovação)
- OK: Painel da Central recebe cadastro e assinatura com o conteúdo de origem (reel-jiboia)
- OK: Fila de saída do app sem itens mortos
- OK: Com a Central FORA do ar o cadastro do usuário funciona normalmente (303)
- OK: Eventos ficam na fila persistente do app
- OK: Central volta: a fila é entregue sozinha (reenvio) e a atribuição aparece
RESUMO: 26/26 verificações OK

## Limites (o que é simulação)
- Processador de pagamentos falso (`scripts/e2e_app_server.py`): os handlers reais do app rodam, mas o estado da assinatura/contestação vem do falso. Webhook real do processador em modo de testes: **não verificado**.
- Painel: verificado só que o funil recebe `cadastro`/`assinatura` com o conteúdo de origem (`reel-jiboia`); cobertura numérica detalhada fica nos testes da Central.
- No teste o token de operador é o do proprietário (papel superior); em produção usar operador dedicado.
- Cadastro por login com Google ainda não emite evento (sem `ref` no fluxo). Pendência.
- Pagamento de comissões: desligado (`payouts_enabled=false`) e confirmado no teste; nenhuma regra/valor da Central foi alterada fora do banco local de teste.
- Para publicar: exige a janela de segunda 22h–23h (Brasília), backup, suíte completa, staging e autorização do proprietário.


## Receita e reembolso (20/12/2026)
- A cada evento do processador de pagamentos e a cada 10 minutos, a ponte envia à Central `receita` de cada fatura de
  cartão paga e de cada pedido Pix pago, em reais (valor/100), uma única vez (id `receita:inv:<fatura>` ou `receita:pix:<pedido>`),
  com o canal de origem (utm_source) da conta. Reembolso total envia `reembolso` com o mesmo valor.
- Pagamentos em outra moeda não são enviados como receita (a Central soma só reais; nenhuma conversão de câmbio inventada).
- Nenhum dado pessoal: só o pseudônimo da conta, valor, moeda, data e origem. Requer a migração 013 da Central.
