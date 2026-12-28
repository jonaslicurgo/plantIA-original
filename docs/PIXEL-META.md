# Pixel da Meta e API de Conversões — documento interno

Estado em 20/12/2026: implementado e testado **somente em desenvolvimento** (branch local `pixel-meta`). Está **desligado** no aplicativo e na página de vendas e **não foi publicado**. Nenhuma chamada real à Meta foi feita (testes com endpoint e SDK falsos).

- **Pixel oficial:** `1466684915624965` (16 dígitos). Fica em `plantia/ads_pixel.py` (`META_PIXEL_ID`, validado por `^\d{15,16}$` ao carregar) e em `pagina-vendas/site/config.js` (`adsPixel.meta.id`). O teste `test_pixel_id_is_fixed_and_valid` falha se outro número de 15 a 16 dígitos aparecer no código.
- **Reaproveita** a estrutura do pixel do TikTok (`docs/PIXEL-TIKTOK.md`): a mesma escolha de consentimento, o mesmo cookie, as mesmas tabelas, o mesmo `ads-pixel.js`/`ads.js`, o mesmo cookie curto de checkout e a mesma varredura de pagamentos. Nada foi duplicado: as plataformas são um laço sobre `PLATFORMS = ("tiktok", "meta")`.

## Eventos
| Evento | Onde dispara | Quando | event_id |
|---|---|---|---|
| `PageView` | navegador (app e página de vendas) | toda página, só depois do aceite | automático |
| `ViewContent` | navegador | app: `/assinatura` (planos); página de vendas: a seção `#planos` entra na tela. Uma vez por visita (`sessionStorage`). `content_type=product`, `content_ids=["planos"]`; `value`/`currency` só se a página do app mostra um único valor e moeda (nunca inventados; na página de vendas vai sem valor, pois os preços dependem do mercado) | — |
| `CompleteRegistration` | navegador + servidor | cadastro (e-mail ou Google) | `reg-<id da conta>` nos dois |
| `InitiateCheckout` | navegador + servidor | envio do formulário de cartão ou Pix | `chk-…` gerado no navegador e repassado ao servidor pelo cookie `planet_ads_checkout` (15 min) |
| `Purchase` | **somente servidor** | depois da confirmação do pagamento: fatura de cartão paga (`card_invoices`) ou pedido Pix `paid` (`pix_orders`), pela varredura `sweep_payments` | `pay-<fatura>` / `pix-<pedido>` |

- **Purchase nunca sai do navegador**: não há `fbq('track','Purchase')` em nenhum script (teste `test_script_never_sends_purchase_and_has_no_noscript_pixel`). Também não é disparado no clique nem no retorno do checkout.
- **Valor:** centavos viram decimais (`value`/100), moedas sem decimais (`ZERO_DECIMAL`) ficam inteiras; `currency` é a da cobrança real.
- **action_source:** eventos de navegador (cadastro, checkout) vão como `website`, com `event_source_url` e `client_user_agent`. O Purchase da varredura não tem navegador nem página; vai como `system_generated` (valor documentado pela Meta para conversões que acontecem automaticamente). [NÃO VERIFICADO] se a Meta otimiza campanhas de site com esse tipo; se não, a alternativa é guardar o agente do navegador e a URL no consentimento (dado adicional, exigiria atualizar a política).
- **Eventos automáticos desligados:** `fbq('set','autoConfig',false,<id>)` antes do `init` (sem clique em botão nem microdados). Atenção: a *Correspondência avançada automática* e outras opções do pixel são configuradas **no Gerenciador de Eventos**; mantenha-as desligadas para não coletar campos de formulário.

## API de Conversões (preparada, desligada sem token)
- `POST https://graph.facebook.com/v27.0/<pixel>/events`, JSON. O token (`PLANET_META_CAPI_TOKEN`) vai **só no corpo** (`access_token`), nunca na URL, em log, no código ou em arquivo; o log registra apenas plataforma, evento e tipo do erro.
- Corpo: `data[{event_name, event_time, event_id, action_source, event_source_url, user_data, custom_data}]` e, se houver, `test_event_code` (`PLANET_META_TEST_EVENT_CODE`).
- `user_data`: `em` (SHA-256 do e-mail, aparado e em minúsculas, em lista), `external_id` (SHA-256 do id da conta, em lista), `client_ip_address`, `client_user_agent`, `fbp`, `fbc`. E-mail em claro nunca é enviado.
- `fbp`: cookie `_fbp` do pixel (ou `planet_fbp`, trazido da página de vendas). `fbc`: cookie `_fbc` ou, na falta dele, montado como `fb.1.<ms>.<fbclid>` com o `fbclid` guardado (só com aceite). O carimbo de tempo é o do primeiro registro no aplicativo, não o do clique original.
- Resposta: só vale como envio se vier sem `error` e com `events_received` igual ao enviado; do contrário a compra volta a ser tentada na próxima varredura (o registro de envio é liberado).
- Eventos com mais de 6 dias não são enviados (a API recusa o pedido inteiro se algum passar de 7 dias).
- **Conferido na documentação oficial (20/12/2026, developers.facebook.com):** formato de `em`/`external_id`/`fbc`/`fbp`, valores de `action_source`, exigência de `event_source_url` e `client_user_agent` para eventos de site, regra de deduplicação (mesmo `event_name` + `event_id`, janela de 48 h) e limite de 7 dias em `event_time`. Versão: `v27.0` (a atual, conferida nas respostas reais da Graph API em 20/12/2026; constante `META_API_VERSION`). Recebimento real comprovado pelo `/stats` do pixel (CompleteRegistration do servidor, staging).
- **Compra (Purchase):** o primeiro pagamento confirmado até 24 h depois de um checkout vai como `action_source: website`, com `event_source_url` (página de planos) e `client_user_agent` guardados no checkout (colunas `agent`, `page`, `checkout_at` de `ads_consent`, apagadas na recusa). Renovações automáticas vão como `system_generated` (exemplo da própria Meta). A documentação diz que todos os valores de `action_source` permitem mensuração e otimização.

## Deduplicação
- **Navegador + servidor:** a Meta descarta o par com o mesmo `event_name` e `event_id` (`eventID` no navegador).
- **Registro local por plataforma:** `ads_events_sent` guarda cada envio uma vez. A chave do TikTok continua sendo o `event_id` puro (linhas existentes intactas); a da Meta é `meta:<event_id>`. Assim as duas plataformas não se bloqueiam, e avisos de pagamento repetidos ou varreduras repetidas não reenviam (testes: webhook 3x e varredura 3x enviam 1 vez; falha da Meta não afeta o TikTok e só a Meta é refeita).
- **Migração (aditiva, compatível):** `ads_consent` ganha as colunas `fbp` e `fbc` (`ALTER TABLE … ADD COLUMN`, feita por `ads_pixel.init()` só se faltarem). Sem mudança de chave primária.
- **Reverter só a Meta:** `DELETE FROM ads_events_sent WHERE event_id LIKE 'meta:%'; ALTER TABLE ads_consent DROP COLUMN fbp; ALTER TABLE ads_consent DROP COLUMN fbc;` (SQLite 3.35+). Exige autorização do proprietário.

## Consentimento e privacidade
- **Mesma escolha** do TikTok, em `/preferencias-privacidade` ("Publicidade"). Desde 28/12 (decisão do proprietário) há um aviso na entrada (faixa no rodapé, "Aceitar"/"Recusar" iguais, sem JavaScript também funciona); a caixa facultativa do cadastro saiu. Sem resposta = sem pixel e sem evento. `FirstIdentification` (evento personalizado, navegador + servidor, `fid-<conta>`) segue a mesma escolha.
- **`NOTICE_VERSION` passou de `v1` para `v2`** (app e página de vendas). Motivo: entrou um novo destinatário dos dados (a Meta); um aceite `v1` foi dado só para o TikTok e por isso passa a contar como "não escolhido" (o visitante decide de novo, nas preferências). O app agora confere a versão do cookie (antes só a página de vendas conferia). Reverter a versão volta a valer os aceites antigos.
- **Sem aceite:** nada é carregado, gravado ou enviado: nem `fbevents.js`, nem cookies, nem `fbclid`, nem evento do servidor.
- **`<noscript>` do código-base da Meta não é usado:** ele carrega `https://www.facebook.com/tr?...ev=PageView` mesmo sem JavaScript e **sem consentimento**, o que violaria a escolha. O custo é não medir visitantes sem JavaScript.
- **Recusa:** apaga `_fbp` e `_fbc` (no endereço e no domínio comum), `planet_fbclid`, `planet_fbp`, o vínculo da conta (`ads_consent`) e desvincula os registros de envio da conta; a página de vendas também apaga `_fbp`/`_fbc` ao ver a recusa. `_ttp`/`ttclid` seguem como antes.
- **Entre página e app:** o `fbclid` (lido da URL de chegada) e o `_fbp` (só com aceite) seguem nos links da página para o app como `fbclid`/`fbp`; o app só os guarda com aceite (30 dias).
- **Política de privacidade:** nova seção "Medição de publicidade (Meta)" nos 12 idiomas (`plantia/locales/legal/*.json`), no mesmo padrão da do TikTok, e `ads.notice` (texto das preferências) no plural em 12 idiomas, sem citar fornecedores. A política segue como minuta até revisão profissional. Fora dela e do painel nenhum texto público cita a Meta (`tests/test_public_disclosure.py`).
- **CSP/cabeçalhos:** o código não define Content-Security-Policy (conferido). Se for adicionada, liberar `script-src https://connect.facebook.net` e `connect-src https://www.facebook.com https://connect.facebook.net` só quando `PLANET_META_PIXEL=1`.

## Variáveis e chaves
| Onde | Nome | Para quê |
|---|---|---|
| App | `PLANET_META_PIXEL=1` | liga a Meta (script, cookies, eventos) |
| App (segredo) | `PLANET_META_CAPI_TOKEN` | liga a API de Conversões; sem ele só o navegador mede |
| App (só staging) | `PLANET_META_TEST_EVENT_CODE` | código da aba "Testar eventos" |
| App | `PLANET_ADS_COOKIE_DOMAIN` | domínio comum (já usado pelo TikTok) |
| Página | `adsPixel.meta.enabled: true` em `config.js` | liga a Meta na página de vendas |

## Como ligar
1. Staging: `PLANET_META_PIXEL=1`, `PLANET_META_CAPI_TOKEN` (colocado pelo proprietário) e `PLANET_META_TEST_EVENT_CODE`; página com `meta.enabled: true`. Aceitar nas preferências, navegar, cadastrar, iniciar checkout (Sandbox), conferir em "Testar eventos".
2. Produção só com autorização, na janela de manutenção (ver `docs/PUBLICACAO-PIXEL.md`), sem `PLANET_META_TEST_EVENT_CODE`.

## Como reverter
- **Desligar:** apagar `PLANET_META_PIXEL` (app) e voltar `meta.enabled: false` (página). Nada mais muda; o TikTok continua como estava.
- **Apagar os dados e as colunas:** ver a migração acima.

## Testes
- `tests/test_ads_pixel.py` (59 testes, 30 anteriores + 29 novos): sem aceite zero script/evento/cookie; aceite v1 não vale; `data-meta` só com a flag; eventos com o mesmo id no navegador e no servidor; payload com hashes e sem e-mail em claro; token só no corpo e nunca em log; Purchase só com pagamento confirmado e uma vez (varredura repetida, Pix, cartão, retentativa); TikTok e Meta independentes; recusa apaga `_fbp`/`_fbc`; política nos 12 idiomas; flags desligadas = página idêntica.
- `tests/e2e/funil_pixel` (Chromium real, SDKs e APIs falsos) cobre a Meta junto com o TikTok: zero requisições antes do aceite; `PageView`, `ViewContent`, `CompleteRegistration` e `InitiateCheckout` no navegador com `eventID` igual ao do servidor; `Purchase` só no servidor, uma vez com o webhook repetido 3 vezes; recusa apaga os cookies.
- A responsividade não foi retestada: nenhum layout foi alterado.

## O que falta configurar na Meta (nada disso foi feito nem verificado)
- [ ] **Domínio verificado** no Business Manager (Segurança da marca → Domínios) para o domínio da página e do app. [NÃO VERIFICADO]
- [ ] **Token da API de Conversões** gerado pelo proprietário no Gerenciador de Eventos (Configurações do pixel → API de Conversões → Gerar token) e colocado como `PLANET_META_CAPI_TOKEN`. Nunca em código, chat ou arquivo.
- [ ] **Código de teste** da aba "Testar eventos" (`PLANET_META_TEST_EVENT_CODE`, só no staging).
- [ ] **Conferir no "Testar eventos"** que cada evento chega do navegador e do servidor e aparece como "Desduplicado". [NÃO VERIFICADO]
- [ ] **Priorização de eventos / Medição Agregada de Eventos** (limite de 8 eventos por domínio, relevante para iOS 14.5+): escolher a ordem entre `Purchase`, `InitiateCheckout`, `CompleteRegistration`, `ViewContent`, `PageView`. [NÃO VERIFICADO se ainda se aplica ao seu tipo de conta]
- [ ] **Correspondência avançada automática** e outras coletas automáticas do pixel: manter desligadas (o código já desliga os eventos automáticos de botão/microdados).
- [ ] **Conversão personalizada / objetivo da campanha** apontando para `Purchase` (valor em BRL; para o mercado internacional, USD).
- [ ] Confirmar com a assessoria jurídica a revisão da política (seção da Meta) e a transferência internacional.
