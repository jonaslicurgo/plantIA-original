# Marketing orgânico: requisitos externos, limitações, custos e ativação

Atualizado em 16/12/2026. Estado: **simulação**. Nada foi publicado e nenhuma conta da Meta foi acessada.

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
- Começar com `PLANET_MKT_MAX_DIARIO=3`. Isso dá cerca de 2 semanas de material e, com a janela de 45 dias, cerca de 1 por dia de forma sustentada.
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
- o comando `token` avisa 15 dias antes de expirar;
- com usuário do sistema, o token não expira;
- `renovar-token` só serve para token de usuário de longa duração e grava apenas no cofre.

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
