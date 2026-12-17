# Marketing orgânico automatizado do PLANET-IA

Publica no Instagram **@planetia.contato** e na Página do Facebook **Planet-ia** pelas APIs oficiais da Meta (Graph API).

**Estado atual: modo SIMULAÇÃO.** Nenhuma chamada de rede é feita e nada é publicado. A publicação real exige a autorização do proprietário (ver `ATIVACAO-E-REQUISITOS.md`).

## Isolamento

- Pasta própria (`marketing_organico/`). O aplicativo não importa este módulo, e ele fica **fora da imagem de produção**: o `.dockerignore` só inclui `plantia/`, `scripts/` e `ops/`. Há teste para isso.
- Usa só a biblioteca padrão do Python, o Pillow (já nas dependências) e o ffmpeg. Nenhuma dependência nova.
- Os dados locais (fila, mídia gerada, painel) ficam em `marketing_organico/dados/`, que não vai para o git. `PLANET_MKT_DADOS` muda esse local.
- O banco botânico do app é **somente lido** (fichas revisadas, sem rede).

## Agentes coordenados (`orquestrador.py`)

| Etapa | Arquivo | O que faz |
|---|---|---|
| Pesquisa botânica | `pesquisa.py` | Lê do banco do app os fatos em pt-BR, cada um com a fonte (NC State Extension, NIH·NCCIH, ASPCA, Embrapa, U.S. FWS). **Exclui** campos de saúde, medicina, consumo e cosmética. Aceita fotos só com licença CC BY, CC BY-SA ou domínio público. |
| Estratégia editorial | `estrategia.py` | Grade de até 10 conteúdos por dia, em horários de Brasília, com feed, carrossel, Reels e Stories. Não repete espécie no mesmo dia. Não reutiliza fato, frase ou ângulo dentro da janela (padrão 45 dias). Sem material inédito, o horário fica vazio. Formatos com desempenho fraco perdem horário. |
| Copy (pt-BR) | `redacao.py` | Gancho, fatos com "(Fonte: …)", avisos de segurança, chamada para o app e crédito da foto. No Instagram, o link vai na bio. No Facebook, vai o link oficial `https://planet.meuqi.ia.br` com UTM. No máximo 5 hashtags. |
| Brief visual e mídia | `midia.py` | Brief (formato, paleta do app, textos por cartão, texto alternativo, crédito). As artes são geradas localmente: 1080×1350 para feed e carrossel, 1080×1920 para Stories, e Reels de 8 s em H.264 com AAC. Peças já aprovadas de `campanha/` são copiadas sem alteração. Geração paga por IA fica **desligada**. |
| Revisão factual e jurídica | `revisao.py` | Reprova: alegação médica ou de consumo, promessa, preço ou promoção, fornecedor ou tecnologia, link fora dos domínios oficiais, e-mail diferente do oficial, fato alterado, falta de fonte, falta de crédito ou licença proibida, falta de aviso em conteúdo de toxicidade, limites da plataforma, texto duplicado ou parecido demais, e nota de qualidade abaixo de 70. |
| Programação e fila | `armazenamento.py` | Fila em SQLite (WAL) com chave de idempotência única e reserva atômica. A auditoria registra tudo, só acrescenta e redige segredos. |
| Publicação | `publicacao.py` + `meta_api.py` | Containers do Instagram (imagem, carrossel, Reels, Stories) e Página (foto, multifoto, Reels, Stories). Retentativas limitadas com espera crescente. Conciliação quando a resposta se perde. Token ou permissão com problema **param a fila**. |
| Tokens | `tokens.py` | `debug_token` com alerta 15 dias antes de expirar, conferência de permissões, renovação permitida pela Meta (gravada só no cofre 0600, fora do repositório) e verificação das contas. |
| Métricas | `metricas.py` | Insights por publicação: de 24 h a 7 dias para feed, carrossel e Reels; de 1 h a 23 h para Stories. Nomes de métricas configuráveis. Os resultados ajustam a grade. |
| Painel | `painel.py` | HTML com o modo, a fila, o token, a verificação, o desempenho por formato e o calendário de 14 dias. |
| Simulador | `simulador.py` | Graph API simulada, usada no modo simulação e nos testes. Injeta falhas, perda de resposta, expiração de token, limite, processamento de vídeo e insights. |

## Modos (`PLANET_MKT_MODO`)

| Modo | Planeja e revisa | Aprova | Envia à Meta |
|---|---|---|---|
| `simulacao` (padrão) | sim | automática, só na simulação | nunca: usa o simulador e recusa a rede |
| `rascunho` | sim | só o proprietário (`aprovar`) | não; `verificar` faz só leituras |
| `publicacao` | sim | proprietário, ou automática se ele ativar com `--autoaprovar` | só depois de `ativar` no terminal do proprietário |

Interruptores de emergência: `python -m marketing_organico desativar --por <nome>` ou `PLANET_MKT_PAUSA=1`.

## Comandos

```bash
python -m marketing_organico planejar --dia amanha --dias 1
```

```bash
python -m marketing_organico publicar
```

```bash
python -m marketing_organico painel
```

Os demais são `verificar`, `token [--rede]`, `renovar-token --rede`, `rotina-tokens`, `autorizar --rede` e `concluir-autorizacao --rede` (só o proprietário, no terminal dele), `relatorio`, `metricas`, `fila`, `auditoria`, `aprovar <id> --por <nome>`, `rejeitar <id> --por <nome> --motivo <texto>`, `ativar --por <nome>` (só o proprietário) e `desativar --por <nome>`.

**Rotina sugerida:**
- `planejar`: uma vez por dia, à noite, para o dia seguinte;
- `publicar`: a cada 5 minutos;
- `metricas`: de hora em hora;
- `rotina-tokens`: uma vez por dia;
- `relatorio`: uma vez por semana (desempenho por rede e formato).

**Padrões seguros:**
- só Instagram, pelo login do Instagram (`PLANET_MKT_REDES=instagram`, `PLANET_MKT_IG_AUTH=instagram`);
- grade moderada.

A Página do Facebook é ligada à parte, só depois de autorizada (ver `ATIVACAO-E-REQUISITOS.md`, 1-B).

## Testes

```bash
python -m unittest tests.test_marketing_organico
```

São 40 testes, todos em simulação. Também rodam na suíte completa (`python -m unittest discover -s tests`).
