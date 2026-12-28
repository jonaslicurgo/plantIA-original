# Publicador automático da PLANET-IA

Publica Feed, Stories e Reels no Instagram @planetia.contato e na Página Planet-ia do Facebook,
sozinho, pelas tarefas agendadas da nuvem. Não depende de computador ligado nem de sessão aberta.

Esta branch (`publicador`) não é a `main`: nada aqui dispara deploy do aplicativo.

## REGRA PERMANENTE DE MARKETING (20/12/2026): o PLANET-IA é um aplicativo
Toda peça apresenta o PLANET-IA como aplicativo de IA que analisa fotos de plantas, mostra o app funcionando e
convida a experimentar grátis. Regras completas em **`REGRA-MARKETING.md`**; o `publicar.py` recusa peças fora da
regra (`regra_marketing`). Stories precisam de `"regra_marketing": true` no `peca.json` (arte conferida na revisão).

## REGRA OBRIGATÓRIA: toda publicação leva para a página de vendas
Página de vendas oficial: **https://planet.meuqi.ia.br** (nunca use o endereço técnico do aplicativo).
- **Feed e Reels (Instagram):** a legenda precisa ter a chamada para o link da bio (ex.: "👉 Acesse pelo link na bio.").
- **Facebook:** `legenda_facebook` precisa ter o link clicável https://planet.meuqi.ia.br.
- **Stories:** publicados automaticamente nas duas redes. A API da Meta não permite figurinha de link, então
  cada Story leva na arte a chamada "Acesse o link da bio · planet.meuqi.ia.br", aplicada com
  `python3 publicador/cta_story.py arte.jpg story.jpg` (faixa entre y=1440 e y=1650, dentro da área segura),
  e o `peca.json` precisa ter `"cta_na_arte": true`. O link da bio do Instagram aponta para a página de vendas.
  (Regra anterior de figurinha obrigatória substituída por autorização do proprietário em 19/12/2026.)
- O publicador **recusa** peças fora da regra e **confere se a página de vendas está no ar** antes de cada envio.
- A verificação diária alerta se o link da bio do Instagram não apontar para a página de vendas.

## Como funciona
- Duas tarefas agendadas rodam todo dia às **hh:58 (07:58 a 21:58)** e **hh:28 (08:28 a 22:28)**, horário de Brasília.
  Cada execução publica o que estiver na fila com horário até 5 minutos à frente.
  Na prática, cada peça sai no horário marcado ou poucos minutos antes, e as peças marcadas em :00 ou :30 saem certinhas.
- Uma tarefa de **saúde** roda todo dia às 06:47: confere token, permissões, contas e cota.
- Falha temporária: 3 tentativas na hora; o que sobrar é retomado nas execuções seguintes (até 4 rodadas, por até 6 horas),
  com espera crescente entre rodadas (5, 10, 20, 40 min). Veja "Monitoramento e recuperação".
- Não duplica: cada rede tem seu estado em `estado/`, e antes de publicar o script confere as mídias recentes.
- Registros: `registros/AAAA-MM.jsonl`. Alertas aparecem como `ALERTA:` e geram notificação no celular.

## Como colocar uma peça na fila
Crie `fila/AAAA-MM-DD/HHMM_formato_nome/` com a mídia e um `peca.json`:

```json
{
 "data": "2026-12-20", "hora": "12:00", "formato": "feed",
 "titulo": "Texto principal da arte",
 "legenda": "Legenda do Instagram e do Facebook",
 "legenda_facebook": "(opcional) legenda só do Facebook",
 "imagem": "arte.jpg",
 "video": "reel.mp4 (só para Reels)",
 "redes": ["instagram", "facebook"],
 "aprovada": true
}
```

- `formato`: `feed` (1080×1350), `story` (1080×1920, sem legenda: a Meta não aceita legenda em Story por API) ou `reel` (vídeo MP4 H.264 9:16 + capa em `imagem`).
- `aprovada: false` mantém a peça na fila sem publicar (e gera um alerta perto do horário).
- `regra_marketing: true` (obrigatório nos Stories a partir de 20/12/2026): a arte foi conferida pela regra de marketing.
- Para cancelar: apague a pasta ou mude `aprovada` para `false`.
- Para pausar tudo: desative as tarefas agendadas "PLANET-IA publicador" no Claude (claude.ai/code → Rotinas).

## Testes sem publicar
```
python3 publicador/publicar.py --saude
python3 publicador/publicar.py --pendentes --teste --dir exemplo
```
No modo teste, o Instagram só cria containers (não publicados) e o Facebook envia sem publicar e apaga em seguida.

## Credenciais
O token do usuário do sistema `planetia-api` (portfólio PLANET-IA) não expira e fica salvo só no ambiente
da nuvem, nunca em arquivo. O token da Página é obtido a cada execução.

## Monitoramento e recuperação (sem duplicidade)
- **Nunca republica:** rede com `publicado: true` é pulada. Antes do passo irreversível o Instagram ainda reconfere
  as mídias recentes (legenda; horário nos Stories).
- **Estado "em andamento":** `estado/<peça>.json` guarda, por rede, `etapa` (`container_criado`, `publicando`,
  `reel_iniciado`, `reel_finalizando`, `reel_finalizado`, `publicado`), `container`/`video_id` e `atualizado_em`,
  gravados antes de cada etapa. Execução interrompida retoma do container/vídeo existente em vez de criar outro;
  container já publicado mas ainda não listado nunca gera um novo.
- **Trava de execução:** `estado/publicador.lock` (criação atômica, expira em 30 min, renovada a cada peça e
  liberada ao terminar, até em interrupção). Segunda execução simultânea no mesmo checkout sai sem fazer nada
  (evento `execucao_ignorada`). Limite: a trava é local ao checkout; entre ambientes separados a proteção é a
  conferência das mídias na rede social e o estado em git.
- **Falhas:** transitória (timeout, 5xx, 429, limite, container processando) -> nova tentativa com backoff
  (`proxima_tentativa`), até `MAX_RODADAS` (4) e dentro da janela `ATRASO_MAX` (6 h); esgotadas geram alerta.
  Permanente (validação, permissão, mídia inválida) -> `permanente: true`, nunca repetida, alerta imediato.
- **Fora da janela:** peça aprovada não publicada após `ATRASO_MAX` vira `perdida` (alerta único, nunca publica atrasada).
- **Verificação de saúde (somente leitura):** `python3 publicador/monitor.py --verificar [--json]` lista atrasadas,
  perdidas, falhas, erros permanentes, etapas travadas (> 45 min), duplicidades suspeitas (ids distintas para a mesma
  peça/rede nos registros e no estado) e trava velha; sai com código 1 se houver problema. O `relatorio.py` traz a
  seção "Monitoramento".
- **Testes offline** (Meta falsa, cópias temporárias): `python3 publicador/testar_monitor.py` e `python3 publicador/testar_regra.py`.

## Alertas automáticos (fila, links, falhas)

`python3 publicador/monitor.py --alertas` junta a verificação de saúde (atrasadas, falhas, travadas, perdidas,
duplicidades) com: fila vazia ou abaixo da meta de 10 peças aprovadas para o dia seguinte, peças das próximas 48 h
ainda não aprovadas, e links quebrados (imagens/vídeos no endereço público que a Meta baixa, página de vendas e
links das legendas). Sai com código 1 quando há problema. Só faz requisições públicas de leitura (sem token).

## Música nos Reels (desde 28/12/2026)
Um Reel com `musica_instagram` (`audio_id`, `titulo`, `artista`, `fonte`, `audio_volume`, `video_volume`) sai no
Instagram com a música da biblioteca comercial anexada pela plataforma (`audio_configuration`), sobre o
`video_instagram` (narração e efeitos, sem trilha). Se a Meta recusar a música, o publicador publica o `video` com a
trilha própria e a `legenda_sem_musica`, e emite um alerta. O Facebook sempre recebe o `video`. Padrão completo:
`.claude/especialistas-projeto/padrao-musical-reels.md` no ramo de desenvolvimento. Teste: `testar_musica.py`.
