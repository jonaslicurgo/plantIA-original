---
name: planetia-video-studio
description: PLANET-IA Video Studio - produz Reels premium 1080x1920 com áudio sem placa de vídeo (animação quadro a quadro no navegador + FFmpeg), trilha com licença comercial registrada e cortes no tempo da música, narração pt-BR local gratuita, legendas sincronizadas palavra a palavra, verificação automática e prévia obrigatória. Use para criar, refazer ou trocar a trilha de qualquer Reel do PLANET-IA. Nunca publica.
---

# PLANET-IA Video Studio

Código: `publicador/ferramentas/estudio/` (ramo `claude/publicador-estudio`). Tudo local e gratuito: CPU basta.

## Regras inegociáveis
1. **Nunca publicar, agendar, copiar para `publicador/fila/` nem reativar automações.** O estúdio só gera prévias.
2. **Prévia obrigatória:** toda peça sai com `"aprovada": false` e `previa.html`. Só o proprietário aprova, criando
   `aprovacao.json` (`{"aprovado_por": "proprietario", "sha256_video": "<sha256 do reel.mp4>"}`). Qualquer publicador
   futuro deve chamar `video_studio.pode_publicar(pasta)`, que confere o hash: mexeu no vídeo, precisa aprovar de novo.
3. **Música só com licença comprovada** em `trilhas/registro.json` (título, autor, origem, licença, comprovante,
   plataformas). Sucessos de gravadoras e "áudios em alta" não podem ser usados por conta comercial. Não aceitar.
4. Faixas da **Meta Sound Collection valem só para Instagram e Facebook** e não vão para o git (`trilhas/entrada/` é ignorado).
5. Textos e narração seguem `.claude/especialistas-projeto/regra-marketing-app.md`: o app *sugere* a espécie, nada de
   promessa médica, diagnóstico garantido ou segurança para consumo. Não pronunciar nomes de fornecedores.
6. Sem despesas: nada de vozes, bancos de música ou geradores pagos sem autorização expressa do proprietário.
7. A verificação automática **não aprova** a peça: revisão visual e auditiva humana continua obrigatória.

## Passo a passo
```bash
cd publicador/ferramentas/estudio
python3 video_studio.py auditar                       # o que está instalado e o que falta
python3 trilhas.py listar                             # trilhas registradas e licenças
python3 video_studio.py reel 09-reel-calendula 10-reel-duas-fichas --saida SAIDA \
   --repo <raiz do plantIA-original> --telas <capturas do app> --fontes <node_modules/@fontsource> [--trilha ID] [--sem-narracao]
python3 video_studio.py verificar SAIDA/09-reel-calendula/reel.mp4
```
Saída por Reel: `reel.mp4` (H.264/AAC, 30 qps, −14 LUFS, pico ≤ −2 dBFS), `capa.jpg`, `legendas.srt`, `previa.html`,
`peca.json` (trilha, licenças, falas, fotos, medidas, verificação).

## Como cada etapa funciona
| Etapa | Arquivo | Como |
|---|---|---|
| Roteiro e falas | `reels/<id>.json` | `falas`: `t` (início em s), `texto`, `y` (topo da legenda em px), `velocidade` da voz |
| Cenas animadas | `movimento.py` (`PLANOS`) | HTML/CSS com `render(t)` determinística; Playwright tira 30 quadros/s; movimento de câmera, visor, obturador, telas reais do app, tipografia cinética |
| Trilha | `trilhas.py` | análise de andamento e fase em numpy (erro < 0,5 BPM e ~10 ms nos testes); o andamento é ajustado ao do Reel (rubberband, sem mudar o tom, até ±12%) e a música começa num tempo |
| Sincronia | `movimento.py` | cortes, efeitos e entradas de texto em múltiplos do tempo (T = 60/BPM); `verificar` acusa efeito fora da grade (> 20 ms) |
| Efeitos | `movimento.py` | passagem, obturador, toque, brilho, subida — sintetizados (originais), mixados discretos |
| Narração | `narracao.py` | Piper local; cada fala sintetizada à parte (início/fim exatos); recusa falas sobrepostas |
| Legendas | `narracao.py` | queimadas na animação, palavra falada em destaque, linhas equilibradas; também `legendas.srt` (Facebook aceita) |
| Mixagem | `video_studio.py` | música −9 dB sob a voz (ataque 0,12 s, retorno 0,35 s), voz ~15 dB acima, loudnorm −14 LUFS + limitador |
| Verificação | `video_studio.py` + `.claude/central/audiovisual/qualidade.py` | 1080×1920, duração planejada ±0,15 s, áudio presente, −14 ± 1,5 LUFS, pico ≤ −1 dBFS, sem silêncio/tela preta, sincronia |

## Vozes (narração)
- Instaladas em `vozes/` (o git ignora os `.onnx`; ~63 MB cada). Padrão: `cadu`; trocar com `PLANETIA_VOZ=jeff`.
- **cadu** e **jeff** (pt_BR, Piper): dados de treino CC0 e modelo-base CC0, uso comercial livre, sem crédito.
  Licença registrada em `vozes/*.licenca.json`. **faber** não é usada (base treinada com dados CC BY: exigiria crédito).
- Reinstalar (rede: `huggingface.co` e `us.aws.cdn.hf.co` liberados no ambiente):
  `curl -L -o vozes/pt_BR-cadu-medium.onnx https://huggingface.co/rhasspy/piper-voices/resolve/main/pt/pt_BR/cadu/medium/pt_BR-cadu-medium.onnx`
  (e o `.onnx.json` ao lado). Programa: `pip install piper-tts` (GPL-3.0; o áudio gerado não é coberto pela GPL).
- Limite honesto: é voz sintética de boa qualidade, não locutor profissional. Uma gravação humana pode substituir:
  coloque `falas/fala00.wav…` gravados e ajuste os tempos (ou peça ao estúdio para montar a partir do arquivo).

## Trilhas: originais e Meta Sound Collection
- Originais: `python3 trilhas.py compor` (partituras em `trilhas/originais/*.mid`, timbres FluidR3_GM, licença MIT). Livres em qualquer rede.
- **Meta Sound Collection (entrada manual — exige o login do proprietário):**
  1. No computador, com o login da conta do PLANET-IA: abrir `facebook.com/sound/collection` (Sound Collection da Meta).
     O caminho pelo Business Suite muda com frequência; confirme na tela antes de baixar.
  2. Filtrar por gênero/clima. Para o público de 30+ do PLANET-IA: acústico, bossa/MPB instrumental, pop leve, lo-fi,
     "uplifting", "nature", "summer"; **90–130 BPM**; instrumental (sem voz, para não brigar com a narração); final claro.
  3. Baixar o arquivo e tirar um print da página da faixa (título, autor e o aviso de licença).
  4. Registrar:
     ```bash
     python3 trilhas.py registrar ~/Downloads/faixa.mp3 --titulo "Título" --autor "Autor" --origem meta-sound-collection \
        --licenca "Meta Sound Collection — royalty free, uso comercial em produtos da Meta" \
        --comprovante "print salvo em <caminho> + URL da faixa" --plataformas instagram,facebook
     ```
  5. Gerar: `video_studio.py reel <id> --trilha <id-da-faixa> …` (o estúdio ajusta o andamento e alinha os tempos).
  - Alternativa sem baixar: publicar o Reel sem música e escolher a faixa da Sound Collection no próprio Instagram,
    com volume baixo — perde a sincronia fina com os cortes.
- Tendências: conferir a aba Reels e a playlist "Top Músicas Reels Brasil"; usar só como referência de clima e andamento.

## Criar um Reel novo
1. Copiar um plano em `movimento.py` (`reel_*` + entrada em `PLANOS`): cenas em múltiplos de `T`/`B`, efeitos na grade.
2. Criar `reels/<id>.json` com as falas (cada fala termina antes da próxima; legenda fora de títulos e telas).
3. Rodar `reel`, abrir `previa.html`, revisar quadro a quadro e com som, corrigir, rodar de novo.
4. Entregar ao proprietário (vídeo + prévia) e **aguardar a aprovação expressa**.
