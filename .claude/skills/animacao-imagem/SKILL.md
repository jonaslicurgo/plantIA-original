---
name: animacao-imagem
description: Animar imagens existentes - imagem para vídeo com Wan 2.2 (i2v) quando há GPU, ou movimento de câmera gratuito com ffmpeg (Ken Burns) sem GPU - preservando a identidade visual aprovada. Use para dar movimento a fotos de produto, artes e telas.
---

# Animação de imagens

## Caminho A — Wan 2.2 i2v (GPU ≥ 12 GB)
`python .claude/central/audiovisual/wan.py gerar i2v --imagem arte.png --prompt "movimento sutil: ..." --esperar`
A imagem vira o primeiro quadro; descreva só o **movimento** (câmera e elementos), não a imagem inteira.
Use para ambientação; **não** para telas com texto, logotipos ou interfaces (a IA deforma letras).

## Caminho B — ffmpeg, sem GPU, custo zero (sempre disponível)
`python .claude/central/audiovisual/editar.py imagem tela.png cena.mp4 --segundos 5 --formato 9x16 --zoom 1.12`
Ideal para capturas de tela do produto, artes aprovadas e logotipos: preserva 100% do original.

## Parâmetros
Wan: `--quadros 49–121`, `--semente`, `--cfg 4–5` (i2v costuma pedir cfg menor).
ffmpeg: `--zoom 1.05–1.20` (sutil), `--segundos 3–6`, formato do destino.

## Exemplos
- Foto do produto → "slow push-in, leaves gently moving, soft light flicker" (Wan i2v).
- Tela do aplicativo → Ken Burns 1.08 por 4 s + legenda na edição (ffmpeg).

## Critérios de qualidade
Identidade visual intacta (cores, logotipo, tipografia), sem deformação, movimento suave e coerente.
Material oficial da marca nunca é editado destrutivamente: trabalhe numa cópia.

## Recuperação
Deformação no i2v → caminho B. Imagem pequena → use `--formato` com `--modo faixas` em vez de ampliar demais.
