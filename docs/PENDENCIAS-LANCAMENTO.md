# Pendências de lançamento

Requisito permanente do PLANET-IA: simplicidade, clareza e facilidade de uso
para quem tem pouca familiaridade com tecnologia, em celulares e computadores,
nos 12 idiomas, sem reduzir funcionalidades e sem afrouxar segurança, dados ou
regras financeiras.

## Resolvido

| Item | Situação |
|---|---|
| Logout 401 no teste do PWA (`tests/pwa_browser.cjs`) | Não é defeito do app. Em `http://` local o cookie de sessão é `Secure` e a API de requisições do Playwright não o envia. Com `PLANET_INSECURE_LOCAL_HTTP=1` o teste passa por completo, inclusive a saída (303). A saída pelo botão funcionou na navegação simulada (celular e computador, com o PWA ativo). O teste documenta como executá-lo. |

## Obrigatório antes de vender

| Item | Onde |
|---|---|
| Validar no staging: contratação direta, recebimento do código (Resend), cartão e Pix no Sandbox | `docs/ROTEIRO-TESTES-SANDBOX.md` |

## Depois do lançamento (não essenciais)

- Botão "Identificar planta" fica apagado até escolher a foto (os botões "Tirar foto" e "Escolher da galeria" já são a ação principal).
- Diagnóstico e assistente bloqueados no plano gratuito aparecem recolhidos com cadeado; poderiam mostrar o plano necessário sem precisar abrir.
- Texto "Solicitações de IA na última hora 0 / 10" na página de saúde.
- Menções ao "Gemini" nos textos de carregamento e resultado (mantidas por transparência sobre o uso de IA).
- Ao confirmar o e-mail a partir do suporte, o cliente volta ao início (com a confirmação), não ao suporte.
