# Teste ponta a ponta do funil do pixel (local, sem gastos)

O teste refaz o caminho completo do visitante, num navegador de verdade:
- página de vendas → aceite → aplicativo (escolha compartilhada pelo domínio comum);
- cadastro, início do checkout e pagamento confirmado;
- recusa.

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
- **Antes do aceite:** nenhuma chamada ao pixel.
- **Escolha única:** o aplicativo não pergunta de novo.
- **Mesmo event_id:** navegador e servidor usam o mesmo identificador no cadastro (`reg-<conta>`) e no checkout (`chk-…`).
- **Compra:** `pay-<fatura>` é enviada uma só vez, mesmo com o aviso de pagamento repetido 3 vezes.
- **Atribuição:** `ttclid` e `ttp` estão presentes nos eventos do servidor.
- **Recusa:** zero eventos.
