# Atendimento PLANET-IA — integração com a Meta (Messenger, Instagram Direct, WhatsApp)

Documento INTERNO (não publicar). Situação: **planejado/implementado em código, não verificado ao vivo**. Nenhum canal está em produção.
Contato institucional único: planetia.contato@gmail.com.

## Aviso sobre as fontes

A busca foi feita em 15/12/2026. O acesso direto a developers.facebook.com foi bloqueado pela rede da sessão (DNS), então as informações vêm dos **resumos de busca restritos ao domínio oficial**, não da leitura integral das páginas. Tudo o que depende de leitura da página completa está marcado "(não confirmado)". O proprietário deve conferir cada link antes de pedir a revisão.

## 1. Endpoints do robô (decididos)

| Endpoint | Função |
|---|---|
| `GET /webhooks/meta` | Verificação: `hub.mode=subscribe`, `hub.verify_token`, `hub.challenge` (devolve o challenge se o token bate) |
| `POST /webhooks/meta` | Messenger (`object: "page"`) e Instagram (`object: "instagram"`). Valida `X-Hub-Signature-256` (HMAC-SHA256 do corpo bruto com o App Secret), responde 200 rápido, processa depois. Ignora `is_echo`; deduplica por `message.mid` |
| `GET/POST /webhooks/whatsapp` | Mesmo esquema para `object: "whatsapp_business_account"` |

Envio: `POST https://graph.facebook.com/{versão}/me/messages` (Messenger e Instagram, token da Página) e `POST .../{phone-id}/messages` (WhatsApp).

| Variável | Uso |
|---|---|
| `ATD_META_APP_SECRET` | Assinatura do webhook |
| `ATD_META_VERIFY_TOKEN` | Texto que o proprietário inventa e cadastra no painel da Meta |
| `ATD_META_PAGE_TOKEN` | Token da Página (Messenger e Instagram vinculado) |
| `ATD_WHATSAPP_TOKEN`, `ATD_WHATSAPP_PHONE_ID` | WhatsApp Cloud API |
| `ATD_SEND_ENABLED` | Padrão `0` = modo rascunho, nada é enviado de verdade |
| `ATD_GRAPH_VERSION` | Ver recomendação abaixo |

### Versão da Graph API (recomendação)
- A busca oficial indica v26.0 (lançada em 29/07/2026) e v27.0 listada como a mais recente no changelog do Marketing API (introdução 04/11/2026); o conteúdo da v27.0 não foi lido (não confirmado).
- **v21.0 será removida em 21/01/2027** e a v20.0 em 24/09/2026. **Não usar v21.0.**
- O código já usa `v26.0` por padrão (`ATD_GRAPH_VERSION` muda isso); migrar para v27.0 só após ler o changelog.
- Fontes: [versionamento](https://developers.facebook.com/docs/graph-api/guides/versioning) · [v26.0](https://developers.facebook.com/docs/graph-api/changelog/version26.0) · [v26 anúncio](https://developers.facebook.com/blog/post/2026/07/29/introducing-graph-api-v26-and-marketing-api-v26/) · [changelog Marketing API](https://developers.facebook.com/documentation/ads-commerce/marketing-api/marketing-api-changelog)

## 2. Messenger Platform

- **Permissões:** `pages_messaging` (enviar/receber), `pages_manage_metadata` (assinar webhooks da Página), além de `pages_show_list`/`pages_read_engagement` (não confirmado se todas são exigidas).
- **Campos do webhook** (assinar no app e na Página): `messages`, `messaging_postbacks`; outros opcionais (`messaging_seen`, `messaging_referral`, `message_deliveries` etc.) (lista completa não confirmada).
- **Janela de 24 h:** respostas livres só até 24 h após a última mensagem do usuário (pode chegar a 7 dias em casos de anúncio Click-to-Messenger). Fora dela, só tags permitidas e sem conteúdo promocional.
- **Tags:** a página oficial de envio avisa que `CONFIRMED_EVENT_UPDATE`, `ACCOUNT_UPDATE` e `POST_PURCHASE_UPDATE` retornam erro 100 desde 27/04/2026. A tag `HUMAN_AGENT` (resposta humana até 7 dias) exige App Review. O que substitui as tags removidas: (não confirmado). **O robô deve tratar a janela como 24 h e não depender de tags.**
- **Modo desenvolvimento x App Review:** em desenvolvimento, o app só conversa com quem tem função no app (administrador, desenvolvedor, testador). Acesso Avançado (público geral) exige App Review. Segundo a documentação, a revisão não é necessária se o app só atende a Página do próprio dono/empresa (nível "Standard" para funções do app) — interpretar com cautela, pois conversas com clientes reais costumam exigir Acesso Avançado (não confirmado).
- **Verificação da empresa (Business Verification):** exigida para Acesso Avançado a permissões de dados em apps do tipo empresa (não confirmado em página específica).
- **Exigências do app:** URL de política de privacidade e URL/instruções de exclusão de dados cadastradas nas configurações básicas do app (padrão da plataforma; página específica não confirmada). Usar as páginas jurídicas já publicadas do PLANET-IA.
- Fontes: [visão geral](https://developers.facebook.com/documentation/business-messaging/messenger-platform/overview.md) · [enviar mensagens](https://developers.facebook.com/documentation/business-messaging/messenger-platform/send-messages.md) · [política](https://developers.facebook.com/documentation/business-messaging/messenger-platform/policy) · [FAQ](https://developers.facebook.com/documentation/business-messaging/messenger-platform/faq) · [Send API](https://developers.facebook.com/docs/messenger-platform/reference/send-api/)

## 3. Instagram Direct

Duas rotas oficiais:

| | A) API com Login do Facebook (Messenger API for Instagram) | B) Instagram API com Login do Instagram |
|---|---|---|
| Vínculo | Conta profissional do Instagram **vinculada a uma Página** | Conta profissional, sem exigir Página |
| Host / token | `graph.facebook.com`, token da Página | `graph.instagram.com`, token de usuário do Instagram |
| Permissões | `instagram_basic`, `instagram_manage_messages`, `pages_manage_metadata`, `pages_read_engagement`, `pages_show_list` | `instagram_business_basic`, `instagram_business_manage_messages` |
| Webhook | `messages`, `messaging_postbacks`, `messaging_seen`, `messaging_referral`... | Mesmos nomes de campo, com mapeamento próprio |

- **Recomendação para começar: rota A.** Reaproveita o mesmo `ATD_META_PAGE_TOKEN` e o mesmo endpoint `/me/messages` do Messenger, o que combina com a implementação decidida. A rota B exige outro host e outro token (não implementado).
- **Configuração obrigatória no celular/Instagram:** em Configurações → Mensagens e respostas de histórias → Controles de mensagens (ou "Ferramentas conectadas"), ativar **"Permitir acesso a mensagens"** para a Página/app (nome exato do menu: não confirmado).
- **Janela:** 24 h após a última mensagem do usuário (a regra de tags do Instagram é mais restrita; detalhes não confirmados).
- **Webhook:** o objeto é `instagram`; a assinatura é feita no produto Instagram/Webhooks do app.
- Fontes: [começar](https://developers.facebook.com/documentation/business-messaging/instagram-messaging/get-started) · [webhooks de mensagens](https://developers.facebook.com/documentation/business-messaging/instagram-messaging/webhooks) · [webhooks Instagram](https://developers.facebook.com/documentation/instagram-platform/webhooks) · [visão geral](https://developers.facebook.com/documentation/instagram-platform/overview) · [envio com Login do Instagram](https://developers.facebook.com/documentation/instagram-platform/instagram-api-with-instagram-login/messaging-api.md)

## 4. WhatsApp Business Cloud API

- **Número de teste:** o app (tipo Empresa) com o produto WhatsApp recebe um número de teste e permite enviar a até 5 destinatários verificados (limite: não confirmado nesta busca).
- **Token:** o token temporário do painel expira em ~24 h (não confirmado). Para uso contínuo, criar **usuário do sistema** no Gerenciador de Negócios e gerar token **permanente** com `whatsapp_business_messaging` e `whatsapp_business_management`.
- **Janela de atendimento de 24 h:** abre e renova a cada mensagem do cliente; mensagens livres só dentro dela. Fora, só **modelos (templates)** aprovados (marketing, utilidade, autenticação).
- **Cobrança:** desde 01/07/2025 é **por mensagem** (a cobrança por conversa está descontinuada). Modelos são cobrados por mensagem. Resposta de serviço dentro da janela foi gratuita desde 01/11/2024, mas a Meta anunciou **cobrança por mensagem de serviço e utilidade dentro da janela a partir de 01/10/2026**. Se isso já está em vigor e quais as tarifas para o Brasil: **(não confirmado, conferir a tabela de preços oficial)**. Janela de 72 h gratuita para entrada por anúncio Click-to-WhatsApp/botão da Página. Há também a categoria "Meta Business Agent" cobrada por token (não usada aqui).
- **Consequência para o projeto:** manter `ATD_SEND_ENABLED=0` até o proprietário conferir tarifas; custo real só após adicionar forma de pagamento (decisão do proprietário).
- **Verificação da empresa:** necessária para aumentar limites de mensagens, nome de exibição oficial e número próprio em produção (não confirmado em página específica).
- Fontes: [preços por modelo/serviço](https://developers.facebook.com/documentation/business-messaging/whatsapp/pricing/non-template-messages) · [conversa (obsoleto)](https://developers.facebook.com/documentation/business-messaging/whatsapp/pricing/conversation-based-pricing) · [mensagens de serviço](https://developers.facebook.com/documentation/business-messaging/whatsapp/messages/send-messages) · [discussão sobre a janela](https://developers.facebook.com/community/threads/1328420532772816/)

## 5. Requisitos comuns

- **HTTPS público** com certificado válido (staging e produção).
- **Assinatura:** validar `X-Hub-Signature-256` sobre o corpo **bruto**, comparação em tempo constante. Rejeitar com 403 se inválida.
- **Resposta:** 200 rápido (alvo menos de 5 s; o limite exato da Meta não foi confirmado, e a recomendação é responder antes de processar). Processar em segundo plano.
- **Reentregas:** a Meta reenvia se não houver 200; por isso a deduplicação por `mid` (WhatsApp: `messages[].id`).
- **Eco:** ignorar `is_echo` para o robô não responder a si mesmo.
- **Identificação de bot e humano:** a política da Meta pede deixar claro que é automático e oferecer caminho para atendente humano. Usar o *Handover Protocol* do Messenger (opcional) ou instrução "fale com um atendente" que escala para planetia.contato@gmail.com. Detalhes do protocolo: (não confirmado).
- **Dados:** usar mensagens apenas para atender; não vender nem repassar; respeitar exclusão de dados; não guardar tokens em logs.
- **Idiomas:** respostas ao cliente seguem os 12 idiomas do projeto; sem citar fornecedores ou modelos de IA.

## 6. Passo a passo para o PROPRIETÁRIO

Só o proprietário pode fazer (credenciais e contas Meta). Nada disso deve ser feito por agentes.
1. Entrar em developers.facebook.com com a conta de negócio e criar um **app tipo Empresa** (nome institucional).
2. Em Configurações → Básico: copiar o **App Secret** (`ATD_META_APP_SECRET`); preencher URL da política de privacidade e URL/instruções de exclusão de dados.
3. Vincular a **Página do Facebook** do PLANET-IA e converter o Instagram em **conta profissional** vinculada à Página.
4. Adicionar os produtos **Messenger**, **Instagram** e **WhatsApp** ao app.
5. Gerar o **token da Página** (`ATD_META_PAGE_TOKEN`) e, para o WhatsApp, anotar o **Phone Number ID** e criar token de **usuário do sistema** permanente.
6. Inventar um `ATD_META_VERIFY_TOKEN` e colocar as variáveis **no staging** (Railway), nunca no repositório. Manter `ATD_SEND_ENABLED=0` no início.
7. Cadastrar callbacks: `https://<staging>/webhooks/meta` (Messenger e Instagram) e `https://<staging>/webhooks/whatsapp`, com o verify token; assinar os campos `messages` e `messaging_postbacks`.
8. No Instagram, ativar "Permitir acesso a mensagens".
9. Testar em **modo desenvolvimento** com contas que têm função no app (adicionar testadores). Conferir nos logs que a assinatura passa e que o modo rascunho registra a resposta.
10. Só depois ligar `ATD_SEND_ENABLED=1` no staging, com contas de teste.
11. Para atender o público: concluir **Business Verification** e enviar **App Review** (`pages_messaging`, `instagram_manage_messages`, WhatsApp) com vídeo de demonstração.

**Sem aprovação (modo desenvolvimento):** apenas pessoas com função no app recebem e enviam mensagens. Serve para validar webhook, assinatura, respostas e idiomas.

## 7. Resumo por canal

| Canal | O que funciona já | Depende de aprovação | Custo |
|---|---|---|---|
| Messenger | Webhook e respostas a quem tem função no app (modo dev) | Acesso Avançado `pages_messaging` (App Review) e, possivelmente, Business Verification | Sem custo de mensagens (não confirmado para todos os casos) |
| Instagram Direct | Idem, com conta profissional vinculada à Página | Acesso Avançado `instagram_manage_messages` (App Review) | Sem custo de mensagens (não confirmado) |
| WhatsApp | Número de teste com destinatários cadastrados | Número próprio, verificação da empresa, modelos aprovados | Por mensagem; modelos cobrados; mensagens de serviço na janela: gratuitas até 2026, cobrança prevista desde 01/10/2026 (vigência e tarifa não confirmadas) |

Todos os itens acima estão **configurados em código, não executados ao vivo**.
