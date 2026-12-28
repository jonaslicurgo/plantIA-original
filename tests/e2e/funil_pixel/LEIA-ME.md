# Teste ponta a ponta do funil do pixel (local, sem gastos)

> Desde 28/12 há aviso de consentimento na entrada; o roteiro abaixo descreve o comportamento anterior. Os três caminhos atuais estão em `tests/test_consent_banner.py`.

O teste refaz o caminho completo do visitante, num navegador de verdade:
- página de vendas (sem aviso) → "Preferências de privacidade" no rodapé → aceite em "Publicidade" → escolha do plano → cadastro;
- cadastro, início do checkout e pagamento confirmado;
- retirada em "Preferências de publicidade";
- outro visitante, que não escolhe nada.

Nada externo é contactado:
- o pagamento é simulado;
- os e-mails ficam desligados;
- as chamadas à API de Eventos são gravadas num arquivo em vez de enviadas;
- o script da plataforma é substituído por um falso.

Como rodar:
```bash
python3 tests/e2e/funil_pixel/app_local.py /tmp/eventos.log &
(cd pagina-vendas/site && python3 -m http.server 8765 --bind 127.0.0.1 &)
cd /tmp && LOG=/tmp/eventos.log OUT=/tmp node /caminho/para/tests/e2e/funil_pixel/funil.js
```
Os dois endereços usados, `planet.meuqi.localhost:8765` e `app.meuqi.localhost:8000`, imitam `planet.meuqi.ia.br` e `app-planet.meuqi.ia.br`.

Resultado esperado:
- **Sem aviso:** nenhuma caixa, aviso ou texto de consentimento em cadastro, login e instalação; nenhuma chamada ao pixel antes do aceite.
- **Escolha única:** o aceite nas preferências vale também para a página de vendas (cookie no domínio comum).
- **Mesmo event_id:** navegador e servidor usam o mesmo identificador no cadastro (`reg-<conta>`) e no checkout (`chk-…`).
- **Compra:** `pay-<fatura>` é enviada uma só vez, mesmo com o aviso de pagamento repetido 3 vezes.
- **Atribuição:** `ttclid` e `ttp` estão presentes nos eventos do servidor.
- **Sem escolha:** zero eventos, zero chamadas e nenhum cookie de publicidade.
- **Retirada:** o pixel deixa de carregar e os identificadores são apagados.
