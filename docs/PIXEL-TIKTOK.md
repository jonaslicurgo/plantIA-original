# Pixel de publicidade (TikTok) — documento interno

Estado em 19/12/2026: implementado e testado **somente em desenvolvimento**. Está **desligado** no aplicativo e na página de vendas, e não foi publicado.

- **Pixel oficial:** `DCJ72KBC77U59480G8R0`.
  - Fica em `plantia/ads_pixel.py` (`PIXEL_ID`) e em `pagina-vendas/site/config.js` (`adsPixel.id`).
  - O segundo pixel criado na plataforma **não** é usado.
  - O teste `test_only_one_pixel_id_in_code` falha se outro identificador aparecer no código.

## Consentimento (LGPD)
- **Consentimento próprio:** "Publicidade", separado da medição de origem de primeira parte (`docs/RASTREAMENTO-ORIGEM.md`). Base legal: consentimento (art. 7º, I).
- **Substituído em 28/12 (decisão do proprietário):** há um aviso na entrada com "Aceitar"/"Recusar" e a caixa do cadastro saiu; ver `docs/FUNIL-TRAFEGO-PAGO.md`. Registro anterior:
- **Sem aviso, banner, caixa ou texto de consentimento nas telas de cadastro, login, instalação e checkout (decisão do proprietário, 19/12).** As informações ficam na Política de Privacidade; o único controle é a página **"Preferências de privacidade"** (`/preferencias-privacidade`), no rodapé do aplicativo e da página de vendas, com a seção "Publicidade" ("Recusar" e "Aceitar" com o mesmo destaque).
- **Autorização válida:** só o "Aceitar" nas preferências. Cadastro, login (inclusive Google), instalação e pagamento nunca valem como consentimento. Sem escolha: nada é carregado, gravado ou enviado.
- **Antes do aceite:** o `ttclid` do anúncio só viaja no endereço (página de vendas → escolha do plano → cadastro) e não é guardado. Depois do aceite, ele é guardado ao chegar ao aplicativo e segue nos eventos.
- **Revogação:** "Recusar" nas preferências apaga o vínculo da conta (`ads_consent`), o identificador de clique guardado e o cookie `_ttp` da plataforma. Os endereços antigos `/publicidade` e `/medicao-origem` redirecionam para as preferências.
- **Consequência:** como não há pedido nas telas do funil, só quem abre as preferências e aceita é medido pelo TikTok; a medição interna de campanhas (`docs/RASTREAMENTO-ORIGEM.md`) cobre todos os visitantes, de forma agregada e sem cookies.
- **Textos públicos:** nos 12 idiomas, sem citar o fornecedor ("plataforma de anúncios parceira").
  - Aplicativo: chaves `ads.*` em `plantia/locales/`.
  - Página de vendas: `pagina-vendas/site/i18n/publicidade.js` (nome do link "Preferências de privacidade" do rodapé, sempre visível). A página de vendas só lê a escolha e carrega o pixel se o visitante aceitou.
- **Política de privacidade (19/12, autorizada pelo proprietário):** seção "Medição de publicidade (TikTok)" nos 12 idiomas (`plantia/locales/legal/*.json`), que nomeia o TikTok por decisão expressa do proprietário. O documento continua marcado como minuta até a revisão profissional. A seção diz:
  - que, com consentimento, a medição usa uma plataforma de anúncios parceira;
  - quais dados vão para ela: páginas visitadas, eventos (visita, cadastro, início de checkout, compra), e-mail e id da conta **criptografados (SHA-256)**, IP, navegador e identificadores do clique e do cookie da plataforma;
  - a finalidade (medir anúncios), a retenção e a revogação;
  - que pode haver transferência internacional.

## Eventos e como evitamos duplicatas
| Evento | Navegador | Servidor (API de Eventos) | event_id |
|---|---|---|---|
| Visita | `ttq.page()` (app e página de vendas) | — | automático |
| Cadastro (`CompleteRegistration`) | sim, na página seguinte ao cadastro | sim | `reg-<id da conta>` (o mesmo nos dois) |
| Início de checkout (`InitiateCheckout`) | sim, no envio do formulário de cartão ou Pix | sim | aleatório, gerado no navegador e repassado ao servidor por um cookie de 15 min |
| Compra confirmada (`CompletePayment`) | — | sim, só depois da confirmação do pagamento | `pay-<fatura>` (cartão) / `pix-<pedido>` (Pix) |

- **Registro local de envios:** cada evento do servidor é gravado uma única vez em `ads_events_sent`. Repetições do aviso de pagamento ou varreduras repetidas não reenviam.
- **Navegador + servidor:** a plataforma descarta o par que tem o mesmo pixel, evento e event_id.
- **Compra:** depois de cada aviso de pagamento aceito, uma varredura em segundo plano olha as faturas pagas e os pedidos Pix pagos dos últimos 7 dias, só de contas que aceitaram. **O fluxo de pagamento não foi alterado.**
- **Valor:** convertido de centavos, com a moeda real da cobrança.
- **Falhas:** nunca quebram página, cadastro ou pagamento. Uma compra que falhar volta a ser tentada na próxima varredura.

## Atribuição entre a página de vendas e o aplicativo
- **Uma escolha só:** o cookie `planet_ads_consent` (formato `1|0.v1.AAAAMMDD`, 180 dias) fica no domínio comum `meuqi.ia.br`.
  - Página de vendas: `config.js` → `adsPixel.cookieDomain`.
  - Aplicativo: variável `PLANET_ADS_COOKIE_DOMAIN=meuqi.ia.br`.
  - Quem aceita ou recusa na página não é perguntado de novo no aplicativo, e o contrário também vale.
  - Em outros endereços (por exemplo o staging `*.up.railway.app`), o cookie fica só no próprio endereço.
- **Identificadores no clique:** só depois do aceite, os links da página para o aplicativo levam:
  - `ttclid`: o identificador do clique no anúncio, guardado na chegada;
  - `ttp`: o identificador do navegador na plataforma.
  - O aplicativo guarda os dois (30 dias) e os usa nos eventos do servidor. As UTMs continuam sendo repassadas como antes.
- **Validação (19/12):** teste ponta a ponta local em `tests/e2e/funil_pixel/`, com o pagamento e a plataforma simulados.
  - Resultados: nenhuma chamada antes do aceite; o aplicativo não perguntou de novo.
  - Cadastro `reg-2` e checkout `chk-…` com o mesmo event_id no navegador e no servidor.
  - Compra `pay-in-…` (19,90 BRL) enviada uma vez, com o aviso de pagamento repetido 3 vezes; nenhuma duplicata.
  - `ttclid` e `ttp` presentes em todos os eventos do servidor, também quando o cookie da plataforma ficou preso ao endereço da página.
  - Com recusa: zero eventos.

## Como ligar (depois da autorização e do texto jurídico)
1. **Aplicativo:** variáveis `PLANET_TIKTOK_PIXEL=1` e `PLANET_ADS_COOKIE_DOMAIN=meuqi.ia.br` (esta só na produção).
2. **API de Eventos:** variável **secreta** `PLANET_TIKTOK_EVENTS_TOKEN`, com o token de acesso gerado no Gerenciador de Eventos do pixel oficial.
   - Sem o token, só o navegador mede.
   - Para testar, use `PLANET_TIKTOK_TEST_EVENT_CODE` (o código da aba "Testar eventos") só no staging.
3. **Página de vendas:** `adsPixel.enabled: true` em `pagina-vendas/site/config.js`.
4. **Ordem:** staging primeiro (aceitar, recusar e revogar; 12 idiomas; 320–1920 px; árabe), depois produção.

## Como reverter
- **Desligar:** apagar `PLANET_TIKTOK_PIXEL` (app) e voltar `enabled: false` (página).
- **Apagar os dados:** `DROP TABLE ads_consent; DROP TABLE ads_events_sent;`. Exige autorização do proprietário.

## Limites conhecidos
- O cadastro pelo login do Google no navegador gera `CompleteRegistration` (19/12). O login do Google no aplicativo Android não gera, porque não usa cookies do navegador.
- A visita à página de vendas só é medida para quem já aceitou (num cadastro anterior ou nas preferências): sem banner, a primeira visita de um visitante novo não é medida.
- A compra só é medida pelo servidor. Sem o token, compras não são medidas.

## Arquivos
- **Aplicativo:**
  - `plantia/ads_pixel.py`, `plantia/api/ads.py`;
  - página `plantia/templates/privacy_preferences.html` (rota em `plantia/api/origin.py`), estilo em `plantia/static/css/medicao.css`;
  - `plantia/static/js/ads-pixel.js`;
  - ganchos em `plantia/api/routes.py`, `plantia/api/auth.py`, `plantia/security.py` (página pública) e `plantia/templates/base.html`;
  - valores nos formulários de `subscription.html`.
- **Página de vendas:** `ads.js`, `i18n/publicidade.js`, `config.js` (`adsPixel`), link no rodapé de `index.html`.
- **Testes:** `tests/test_ads_pixel.py`.

## Segunda plataforma (Meta) — 20/12/2026
A Meta usa a mesma escolha, as mesmas tabelas e o mesmo `ads-pixel.js` (`docs/PIXEL-META.md`). Efeitos para o TikTok: `NOTICE_VERSION` agora é `v2` (aceites `v1` contam como "não escolhido") e o cookie de consentimento passou a ser conferido por versão também no aplicativo; o registro de envios do TikTok não mudou (chave = `event_id`).
