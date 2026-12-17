# Marketing orgânico: requisitos externos, limitações, custos e ativação

Atualizado em 17/12/2026. Estado: **simulação**. Nada foi publicado e nenhuma conta da Meta foi acessada.

## 0. Diagnóstico da conexão em 17/12/2026

A autorização da Meta **não chegou a nenhum sistema acessível à automação**:

- **Central de Vendas IA:** tem conectores de mensagens do Instagram (Direct), WhatsApp e Meta Ads. Não tem publicação orgânica nem fluxo de autorização (OAuth). As credenciais são digitadas manualmente no cofre dela, e o `docs/STATUS.md` diz que o deploy aguarda autorização e que nenhuma API externa real foi chamada. Não foi alterada.
- **Hospedagem de produção:** nenhuma variável da Meta, do Instagram ou do Facebook em nenhum serviço. Só os nomes foram conferidos, nunca os valores.
- **Esta sessão:** nenhum token da Meta disponível.

Conclusão:
- **Instagram:** não conectado.
- **Página do Facebook:** não autorizada e desligada.
- **Permissões:** não verificáveis sem token.

O passo indispensável do proprietário é a seção 1-A (ou 1-B), feita no terminal dele.

## 1-0. Caminho atual: login unificado do app Central de Vendas IA (conferido na documentação oficial em 17/12/2026)

O app **Central de Vendas IA** usa a **configuração de login unificado** ("API setup with Unified login"). Nesse modelo, o botão **Gerar token** entrega um **token de acesso de usuário do sistema** (Business Integration System User Access Token, mostrado no painel como "System-user access token (SUAT)"), que começa com **EAG**. Esse é o token certo e **não é preciso criar outro app**.

Pela documentação oficial:
- **Endereço:** o token só vale em `graph.facebook.com`. Em `graph.instagram.com` ele não é aceito, e essa era a causa do erro 190 "Cannot parse access token".
- **Conta:** com esse token, `/me` representa o usuário do sistema, e não o Instagram. O ID de @planetia.contato vem de `GET /me/assigned_instagram_accounts`.
- **Publicação:** usa as mesmas chamadas dos outros caminhos (`/{IG_ID}/media`, `/{IG_ID}/media_publish`, `?fields=status_code` e `/{IG_ID}/content_publishing_limit`), mas em `graph.facebook.com`.
- **Permissões:**
  - `instagram_basic` e `instagram_content_publish`, obrigatórias para publicar;
  - `instagram_manage_insights`, para métricas: opcional e não impede publicar.

  Não valem as `instagram_business_*`, que são do login do Instagram. A configuração padrão criada com "Create new configuration" já traz `instagram_basic` e `instagram_content_publish`, mas não traz `instagram_manage_insights`, que se adiciona em "Edit permissions".
- **Acesso:** o padrão basta para contas com função no app. Não precisa de Análise do App.
- **Validade:** por padrão o token não expira. Se a configuração definir 60 dias, isso aparece na pré-visualização da configuração.

O módulo já foi adaptado: `PLANET_MKT_IG_AUTH=unificado` é o padrão. A verificação confere o token (`/me?fields=client_business_id`), a conta compartilhada, a permissão de publicar (pela consulta à cota de publicação, que exige `instagram_basic` e `instagram_content_publish`) e as métricas. Tudo só leitura.

**Passo a passo:**
1. **Guardar o token, sem colar no chat.** Na sessão do Claude, use o **formulário seguro de credencial para `graph.facebook.com`** e cole o token EAG… que você já tem.
   - O token fica no cofre de rede do ambiente e é injetado só nas chamadas a esse endereço, com `PLANET_MKT_IG_TOKEN_PROXY=1`.
   - Nem o Claude, nem os registros, nem o repositório o veem.
   - O segredo salvo antes para `graph.instagram.com` não é usado e pode ser removido nas configurações do ambiente.
2. **Verificar, só leitura.** Em `PLANET_MKT_MODO=rascunho`, rodar:
   ```bash
   python -m marketing_organico verificar
   ```
3. **Só se faltar alguma permissão:** no Meta for Developers, abra o app Central de Vendas IA → **Casos de uso** → **Gerenciar mensagens e conteúdo no Instagram** → **Personalizar** → aba **Configuração da API com login unificado** → **Configurar seu app**.
   - Na pré-visualização da configuração, use **Editar permissões** e marque `instagram_content_publish` (e `instagram_manage_insights`, para métricas).
   - Depois, em **Gerar tokens de acesso**, use **Gerar token** de novo e atualize o cofre.
   - Os nomes em português podem variar conforme a tradução do painel; em inglês são "Use cases" → "Manage messaging & content on Instagram" → "Customize" → "API setup with Unified login" → "Configure your app" → "Edit permissions" / "Generate access tokens" → "Generate token".

Fora desta sessão, no servidor que rodar a automação, a alternativa é o cofre 0600:
```bash
python -m marketing_organico guardar-token --rede instagram
```
Use com `PLANET_MKT_IG_AUTH=unificado`.

Fontes oficiais:
- https://developers.facebook.com/documentation/instagram-platform/instagram-api-with-unified-login/get-started
- https://developers.facebook.com/documentation/instagram-platform/instagram-api-with-unified-login/authentication
- https://developers.facebook.com/documentation/instagram-platform/instagram-api-with-unified-login/permissions
- https://developers.facebook.com/documentation/instagram-platform/content-publishing

### Situação real em 17/12/2026 (verificação somente leitura, `/me/permissions`)

- **Instagram @planetia.contato:** pronto para publicar.
  - Concedidas: `instagram_basic`, `instagram_content_publish`, `instagram_manage_comments` e `instagram_manage_messages`.
  - Conta compartilhada; ID 17841427704855348.
  - Cota: 0 de 100 publicações em 24 h.
  - Falta `instagram_manage_insights` (métricas), que não impede publicar.
- **Página Planet-ia:** **não autorizada no app.** O token não tem nenhuma permissão `pages_*` e `/me/accounts` não lista nenhuma Página. Selecionar a Página junto com o Instagram no Business Suite não basta: ela precisa estar na **configuração do login unificado** (permissões e ativos), e o token precisa ser gerado de novo.

### Página Planet-ia pelo mesmo login unificado (sem app novo)

1. Em **Configurar seu app** → pré-visualização da configuração → **Editar permissões**, marque:
   - `pages_show_list`, `pages_read_engagement` e `pages_manage_posts`, obrigatórias para publicar na Página;
   - `read_insights` (métricas da Página);
   - `instagram_manage_insights` (métricas do Instagram).

   Salve.
2. Em **Gerar tokens de acesso** → **Gerar token**, no login, selecione o portfólio e marque **a Página Planet-ia e o Instagram @planetia.contato** como ativos.
3. Substitua o token no formulário seguro de `graph.facebook.com`, sem colar no chat.
4. Rode `verificar` com `PLANET_MKT_REDES=instagram,facebook`. A Página é conferida à parte: permissões, Página compartilhada e nome.
   - O token da Página é obtido de `/me/accounts` na hora e fica **só na memória**.
   - Se a Página falhar, o Instagram continua.

**Ponto a confirmar no primeiro teste real da Página:** no cofre de rede, o cabeçalho com o token de usuário do sistema convive com o token da Página enviado no parâmetro. A leitura de `verificar` confirma isso antes de qualquer publicação. Se a Meta recusar, a automação deve rodar com o cofre 0600 (`guardar-token`) no servidor de execução.

## 1-0-b. Caminho anterior: login do Instagram (token IGAA…)

Só para apps com a aba "Configuração da API com login do Instagram". Use `PLANET_MKT_IG_AUTH=instagram`, com `graph.instagram.com` e as permissões `instagram_business_*`.

## 1-A. Caminho recomendado: login do Instagram (só o Instagram)

Não precisa de Página nem de usuário do sistema. Escopos: `instagram_business_basic`, `instagram_business_content_publish`, `instagram_business_manage_insights`. Token de 60 dias, renovado automaticamente pela rotina diária (`rotina-tokens`), sempre pela API oficial (`refresh_access_token`).

1. Usar o app já existente **Central de Vendas IA** (não criar outro). Cadastrar a URL de retorno, por exemplo `https://planet.meuqi.ia.br/autorizacao`. A página pode até dar 404: o que importa é o endereço que aparece na barra.
2. No local de execução, configurar:
   - `PLANET_MKT_IG_APP_ID`;
   - `PLANET_MKT_IG_APP_SECRET` (segredo);
   - `PLANET_MKT_REDIRECT_URI`;
   - `PLANET_MKT_COFRE` (arquivo fora do repositório; é criado com permissão 0600).
3. No terminal do proprietário, rodar:
   ```bash
   python -m marketing_organico autorizar --rede instagram
   ```
   Abra o link no navegador, entre como @planetia.contato e aceite.
4. Ainda no terminal, rodar:
   ```bash
   python -m marketing_organico concluir-autorizacao --rede instagram
   ```
   Cole o `code` e o `state` do endereço de retorno. A digitação fica oculta. O `state` vale por 15 minutos e uma única vez, e o token vai só para o cofre.
5. Rodar:
   ```bash
   python -m marketing_organico verificar
   ```
   Confere o token, as permissões, a conta @planetia.contato, o ID e a cota, **separadamente por rede**.

## 1-B. Página do Facebook (opcional, autorizada à parte)

Autorizar o Instagram **não** autoriza a Página. A Página só entra na fila com `PLANET_MKT_REDES=instagram,facebook` e um token de Página com `pages_manage_posts`, `pages_read_engagement`, `pages_show_list` e `read_insights`. A permissão precisa estar concedida **para a Página Planet-ia**: se valer para outra Página, o monitor marca "fora do alvo".

Há dois caminhos:
- `autorizar --rede facebook` e depois `concluir-autorizacao --rede facebook`;
- token de usuário do sistema (R4), mais estável.

Se a Página perder a permissão, só a Página para; o Instagram segue, e vice-versa.

## Frequência

O padrão é `PLANET_MKT_GRADE=moderada`: 2 a 3 posts por dia (18 a 19 por semana), cerca de 1 em 4 de divulgação. O carrossel "Como funciona" sai no máximo 1 vez por semana. Depois de 20 medições, a grade corta sozinha o formato de desempenho fraco. `PLANET_MKT_GRADE=completa` (até 10 por dia) só deve ser usada depois que o banco botânico crescer (seção 5).

> Nunca envie senha, token ou chave pelo chat. Os segredos ficam só em variáveis de ambiente do local onde a automação roda, ou no cofre local com permissão 0600 (`PLANET_MKT_COFRE`).

## 1. Requisitos externos (ação do proprietário)

| # | Requisito | Onde | Situação |
|---|---|---|---|
| R1 | Instagram @planetia.contato como conta **profissional** (Empresa ou Criador) e **vinculado** à Página Planet-ia. Stories pela API exigem conta Empresa. | Meta Business Suite / Central de Contas | Informado como feito; o `verificar` confere |
| R2 | Página e Instagram no mesmo **portfólio empresarial** (Business Manager) | Configurações da empresa | A conferir |
| R3 | **App da Meta** do tipo "Empresa", pertencente ao portfólio, com o produto "Instagram API com login do Facebook" | developers.facebook.com | Pendente |
| R4 | **Usuário do sistema** (Admin) com acesso à Página e ao Instagram, gerando um token de expiração "Nunca" com as permissões da seção 2. É o caminho recomendado: não expira e não depende da sessão pessoal. | Configurações da empresa → Usuários do sistema | Pendente |
| R5 | Acesso das permissões. Para contas administradas por quem tem função no app (o caso do PLANET-IA), o **acesso padrão** costuma bastar. Se o painel exigir **acesso avançado**, serão necessárias Análise do App e Verificação da Empresa (gratuitas, levam dias). | Painel do app | A conferir no painel |
| R6 | IDs: `PLANET_MKT_FB_PAGE_ID` e `PLANET_MKT_IG_USER_ID` (ID do Instagram profissional na Graph API, não o @). O `verificar` confirma que apontam para Planet-ia e @planetia.contato. | Graph API Explorer ou Business Suite | Pendente |
| R7 | **Hospedagem HTTPS pública das mídias.** A Meta baixa imagens e vídeos por URL (`image_url`, `video_url`, `file_url`), e a automação recusa publicar sem `PLANET_MKT_MIDIA_BASE_URL`. | Decisão do proprietário (seção 4) | Pendente |
| R8 | **Onde a automação roda.** Executar `publicar` a cada 5 min, `planejar` 1×/dia, `metricas` 1×/h e `token` 1×/dia, com disco persistente para a fila. Precisa de saída para graph.facebook.com e rupload.facebook.com. | Decisão do proprietário (seção 4) | Pendente |
| R9 | **Link da bio** do Instagram: `https://planet.meuqi.ia.br/?utm_source=instagram&utm_medium=social&utm_campaign=organico-planet-ia`. A API não edita a bio. | App do Instagram | Pendente (manual) |
| R10 | Variáveis: `PLANET_MKT_META_PAGE_TOKEN`, `PLANET_MKT_META_APP_ID` e `PLANET_MKT_META_APP_SECRET` (para depurar o token e gerar o `appsecret_proof`). | Segredos do local de execução | Pendente |

## 2. Permissões necessárias

| Permissão | Para quê |
|---|---|
| `pages_show_list`, `pages_read_engagement` | Achar a Página e ler o vínculo com o Instagram |
| `pages_manage_posts` | Publicar foto, multifoto, Reels e Stories na Página |
| `instagram_basic` | Ler a conta e as mídias, para conciliar e evitar duplicatas |
| `instagram_content_publish` | Publicar no Instagram |
| `instagram_manage_insights`, `read_insights` | Métricas |
| `business_management` | Ativos do portfólio (usuário do sistema) |

O `verificar` lista as que faltarem. Sem elas, a fila **para**: não há tentativa às cegas.

## 3. Limitações das plataformas (conferidas na documentação oficial em 16/12/2026)

**Cota do Instagram**
- 50 publicações por API a cada 24 h; o carrossel conta como 1. O módulo consulta `content_publishing_limit` antes de cada publicação e adia, sem gastar tentativa, se a cota acabar.
- O teto do módulo é de 10 conteúdos por dia.

**Stories pela API (Instagram)**
- Só imagem ou vídeo, e só para conta Empresa.
- **Sem figurinhas**: link, enquete, música, menção e localização ficam de fora. Também não há legenda.
- Por isso o convite para o app é escrito no próprio cartão ("acesse o link do perfil").
- As métricas só existem enquanto o Story está no ar: o módulo coleta entre 1 h e 23 h.

**Reels pela API**
- Sem biblioteca de músicas licenciadas nem áudios em alta. O módulo usa áudio silencioso ou o áudio da peça aprovada.
- Capa: o primeiro quadro.
- Duração do Reels gerado: 8 s.

**Carrossel**
- De 2 a 10 itens, cortados pela proporção do primeiro. As artes são todas 4:5.
- Reels não entram em carrossel.

**Agendamento**
- O Instagram não tem agendamento nativo pela API: a fila do módulo agenda.
- No Facebook, o módulo também publica no horário pela própria fila.

**Página do Facebook**
- Stories por `photo_stories` e `video_stories`; Reels por `video_reels` (envio hospedado).
- Desde 2026, a Meta descontinuou métricas de alcance e impressões da Página. O padrão passou a ser cliques e reações, e os nomes das métricas são configuráveis.

**Versão da API**
- O padrão é a `v26.0`. Configure `PLANET_MKT_GRAPH_VERSAO` quando a Meta descontinuar a versão.

**Texto alternativo**
- Fica no brief. O envio pela API não foi implementado; acrescente-o manualmente se quiser.

## 4. Decisões e custos (nada contratado)

| Item | Custo |
|---|---|
| APIs da Meta, publicação orgânica | Gratuito |
| Geração das artes e dos Reels | Gratuita: local, com Pillow e ffmpeg |
| Geração por IA paga (imagem ou vídeo) | Desligada; exige autorização e orçamento |
| Anúncios | Fora do escopo; nenhuma campanha foi tocada |
| Execução (R8) e hospedagem das mídias (R7) | **Depende da escolha** (abaixo) |

**Opções para R7 e R8 (decisão do proprietário):**
- **(a) Computador do proprietário, sempre ligado, com agendador do sistema.** Custo zero. Ainda falta hospedar as mídias.
- **(b) Serviço separado no provedor de hospedagem já usado, com volume persistente.** Cobrança por uso, a conferir no painel antes de criar. Pode servir as mídias pelo mesmo serviço, em HTTPS.
- **(c) Armazenamento de objetos com camada gratuita, só para as mídias.** Exige conta nova.

Nenhuma opção foi contratada ou configurada.

## 5. Volume real de conteúdo (achado da simulação)

Com o banco botânico atual (23 espécies, cerca de 150 fatos usáveis com fonte, 12 fotos licenciadas), a simulação de 30 dias gerou **41 conteúdos inéditos aprovados**: 10/dia nos 2 primeiros dias, depois 9, 8 e 3, e em seguida só o que ainda é inédito. O sistema **não repete** para completar a cota, e o revisor reprova textos parecidos.

**Recomendações:**
- Começar com a grade moderada (padrão desde 17/12). Ensaio de 7 dias: 19 conteúdos, todos aprovados na revisão. Fotos licenciadas limitam feed e Reels: a mesma espécie pode reaparecer na semana, sempre com fato diferente.
- Para sustentar mais volume, ampliar o banco botânico revisado (novas espécies, fatos e fotos com fonte e licença) pelo fluxo normal do app. O marketing herda automaticamente.
- Não ampliar com texto inventado nem com fontes sem licença comercial confirmada. Os termos de Kew e NC State ainda estão pendentes (auditoria de 16/12).

## 6. Ativação (ordem segura)

1. Cumprir R1–R6 e R10 **sem** colar segredos no chat.
2. No local de execução, configurar `PLANET_MKT_MODO=rascunho`, os IDs e os segredos.
3. Rodar:
   ```bash
   python -m marketing_organico verificar
   ```
   Todos os itens devem sair ✔ (token, permissões, Página Planet-ia, @planetia.contato, cota).
4. Operar 1 semana em **rascunho**:
   - rodar `planejar` diariamente;
   - conferir o `painel`;
   - aprovar item a item:
     ```bash
     python -m marketing_organico aprovar <id> --por "<nome>"
     ```
     ou rejeitar:
     ```bash
     python -m marketing_organico rejeitar <id> --por "<nome>" --motivo "<texto>"
     ```
   - nada é enviado à Meta.
5. Decidir R7 e R8 e configurar `PLANET_MKT_MIDIA_BASE_URL` (HTTPS).
6. Mudar para `PLANET_MKT_MODO=publicacao` e, **no terminal do proprietário**, rodar:
   ```bash
   python -m marketing_organico ativar --por "<nome>"
   ```
   O comando exige terminal interativo, a frase exata e uma verificação bem-sucedida nas últimas 24 h. A aprovação automática dos conteúdos só existe se o proprietário ativar com `--autoaprovar`.
7. Acompanhar o painel e a `auditoria` nos primeiros dias.

**Para parar:**
```bash
python -m marketing_organico desativar --por "<nome>"
```
Ou defina `PLANET_MKT_PAUSA=1`.

**Token:**
- `token [--rede instagram|facebook]` avisa 15 dias antes de expirar;
- `rotina-tokens` (1×/dia) renova sozinho o token do Instagram quando faltam 15 dias ou menos;
- com usuário do sistema, o token de Página não expira;
- `renovar-token --rede facebook` troca o token de usuário de longa duração por um novo token de Página;
- toda renovação grava apenas no cofre 0600 e nunca registra o token.

## 7. O que os testes comprovam e o que não comprovam

**Comprovado em simulação (40 testes):**
- publicação nas duas redes em todos os formatos;
- idempotência e dois processos concorrentes;
- resposta perdida, com conciliação e sem duplicar;
- falha temporária única e persistente (com teto de tentativas);
- erro definitivo e limite de 50 por 24 h;
- vídeo em processamento e container expirado;
- token expirado ou inválido (a fila para) e permissão ausente;
- alerta de expiração, renovação só no cofre 0600 e segredos fora dos registros;
- modos e autorização;
- revisor bloqueando alegações, links, preços, tecnologia e licenças;
- métricas, painel e isolamento do app.

**Não comprovado:**
- comportamento real da Meta com as contas do PLANET-IA, porque não há token. O primeiro contato real deve ser o `verificar`, somente leitura;
- aceitação das mídias por URL pública;
- nomes exatos das métricas disponíveis na versão em uso.
