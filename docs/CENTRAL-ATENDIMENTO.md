# Central de Atendimento Inteligente — v1

Documento interno do painel. Não copiar para textos públicos.

## O que é
É o robô de atendimento do PLANET-IA. Ele se apresenta como "assistente virtual oficial do PLANET-IA", responde em português do Brasil e encaminha para a equipe humana o que não souber responder.

## Arquitetura (reutilizável)
- `plantia/central_atendimento/` é o núcleo genérico (fica dentro de `plantia/` porque a imagem do deploy só copia essa pasta) e **não depende do PLANET-IA**. Para usar em outro app, basta fornecer:
  - um engine SQLAlchemy;
  - uma base de conhecimento em JSON;
  - os marcadores (`{email}`, `{precos}` etc.);
  - opcionalmente, uma função de IA.
  - `nucleo.py`: o motor. Processa nesta ordem, da mais barata para a mais cara:
    1. duplicadas;
    2. canal e robô desligados;
    3. limites de volume e repetição;
    4. conversa já assumida por humano;
    5. tentativa de manipulação das instruções;
    6. pedido de humano, reembolso ou reclamação;
    7. base de conhecimento;
    8. saudação;
    9. cache;
    10. IA (com teto diário de custo e limite por conversa);
    11. encaminhamento para humano.
  - `canais.py`: conectores da Meta. Verificação do webhook, assinatura `X-Hub-Signature-256`, leitura de eventos do Messenger, do Instagram e do WhatsApp, e envio pela Graph API.
  - `armazenamento.py`: tabelas `atd_*`. Contatos pseudonimizados por HMAC, dados pessoais mascarados antes de gravar, uso e custo por dia, cache e retenção configurável.
- A ligação com o PLANET-IA fica em `plantia/atendimento_planet.py`:
  - os preços vêm do banco (`commercial_prices`, mercado BR), sem valores fixos no texto;
  - o e-mail vem de `support.contact_email()` (planetia.contato@gmail.com);
  - a IA usa a mesma chave e o mesmo modelo já configurados.
- Base de conhecimento: `plantia/data/atendimento_kb.pt-BR.json`, com 25 itens extraídos das fontes oficiais do repositório. Editar esse arquivo muda as respostas.

## Assistente dentro do aplicativo (prioridade atual)
- Um botão flutuante (canto inferior, respeitando a área segura do iPhone) aparece **só para clientes logados**, no app do cliente. Não aparece no painel administrativo, nas telas de entrada nem em idiomas que ainda não têm base de conhecimento (hoje só pt-BR).
- No celular a conversa abre em tela cheia; no computador, numa janela de 380×560. Tem rótulos acessíveis, fecha com Esc, devolve o foco ao botão e funciona nos temas claro e escuro.
- Canal `app`: o cliente é identificado pela própria conta. A conversa **não passa pelo medidor de consultas**, então não gasta a franquia de identificação.
- O histórico do cliente fica em `GET /api/atendimento/historico` e mostra só a conversa dele. As respostas da equipe, dadas pelo painel, aparecem na janela; com a conversa aberta, a janela consulta novas respostas a cada 20 s.
- Depois de encaminhada, a conversa volta ao robô se a equipe não responder em 12 h (o prazo é ajustável no painel).
- Textos do botão e da janela nos 12 idiomas (`atd.*` em `plantia/locales`). Para ativar outro idioma, basta criar `plantia/data/atendimento_kb.<idioma>.json`.
- Integrações externas (Messenger, Instagram, WhatsApp) ficam **desligadas por padrão**. O código está preservado.

## Rotas
| Rota | Uso |
|---|---|
| `GET/POST /webhooks/meta` | Messenger e Instagram Direct |
| `GET/POST /webhooks/whatsapp` | WhatsApp Cloud API |
| `POST /api/atendimento/mensagem` | Site e aplicativo: `{"sessao": "<16-64 caracteres>", "texto": "..."}`. Público, com limite de 20/min por IP |
| `/admin/atendimento` | Painel: canais, simulador, uso e custos, conversas e configurações |

## Painel (`/admin/atendimento`, no host administrativo)
- Liga e desliga o robô, a IA e cada canal.
- Edita a saudação, a mensagem de encaminhamento, a mensagem "não sei" e instruções extras.
- Define o teto diário de custo da IA, os limites por contato e a retenção do histórico.
- Simulador: conversa com o robô sem enviar nada às redes.
- Conversas: a equipe responde, assume (o robô fica em silêncio), devolve ao robô ou resolve.
- Uso diário mostra respostas pela base, pelo cache e pela IA, além de tokens, custo estimado, encaminhamentos e bloqueios.

## Padrões seguros (nada gasta, nada é enviado)
- `ia_ativa = false`: só a base de conhecimento responde. Custo zero.
- `ATD_SEND_ENABLED=0`: as respostas ficam como **rascunho** no painel e nenhuma mensagem sai do servidor.

## Variáveis de ambiente (só no Railway, nunca no repositório)
`ATD_META_APP_SECRET`, `ATD_META_VERIFY_TOKEN`, `ATD_META_PAGE_TOKEN`, `ATD_WHATSAPP_TOKEN`, `ATD_WHATSAPP_PHONE_ID`, `ATD_SEND_ENABLED` (0/1), `ATD_GRAPH_VERSION` (padrão v26.0), `ATD_HASH_SECRET` (opcional; sem ele, usa `PLANET_SECRET_KEY`).

## Ativação (staging primeiro)
1. Publicar a branch no staging, dentro do fluxo normal.
2. No painel do staging, testar pelo simulador.
3. Seguir `docs/ATENDIMENTO-META.md`, seção 6, para criar o app Meta, gerar os tokens e cadastrar os webhooks.
4. Conversar a partir de uma conta com função no app e conferir a resposta em **rascunho** no painel.
5. Ligar `ATD_SEND_ENABLED=1` no staging e testar com contas de teste.
6. Ligar a IA no painel, se desejado, com teto baixo (ex.: US$ 0,50/dia).
7. Para produção, usar a janela de manutenção, com autorização do proprietário.

## Limitações conhecidas da v1
- Atende só em pt-BR. Os outros 11 idiomas exigem bases traduzidas, uma por idioma (o núcleo já aceita).
- O custo exibido é uma estimativa, calculada com os preços por milhão de tokens configurados no código. Confira a cobrança real no console da IA.
- Não há protocolo de transferência nativo da Meta (handover). O encaminhamento é feito pelo painel.
- Mensagens fora da janela de 24 h da Meta não são enviadas pelo robô.
