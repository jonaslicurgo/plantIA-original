---
name: edicao-automatizada
description: Edição automatizada com ffmpeg (local e gratuita) - reenquadrar para 9:16/1:1/4:5/16:9, juntar cenas com transição, legendas queimadas, narração e música com ducking e normalização de volume, cartelas e animação de fotos. Use para montar o vídeo final a partir das cenas aprovadas.
---

# Edição automatizada (`.claude/central/audiovisual/editar.py`)

| Tarefa | Comando |
|---|---|
| Reenquadrar | `editar.py formatar in.mp4 out.mp4 --formato 9x16 [--modo faixas]` |
| Juntar com transição | `editar.py juntar final.mp4 c1.mp4 c2.mp4 c3.mp4 --transicao 0.4 --formato 9x16` |
| Legendas (SRT) | `editar.py legendar final.mp4 legendas.srt final-leg.mp4 --tamanho 16` |
| Narração + música | `editar.py audio final-leg.mp4 entrega.mp4 --narracao voz.wav --musica trilha.mp3 --volume-musica 0.25` |
| Foto com movimento | `editar.py imagem foto.png cena.mp4 --segundos 5 --zoom 1.1` |
| Cartela de texto | `editar.py cartela cta.mp4 --texto "Teste grátis" --segundos 3` |

Saída: H.264 + AAC, yuv420p, 30 fps, +faststart; áudio normalizado em -14 LUFS (referência das redes).
Formatos: 9x16 = 1080×1920 (Reels/TikTok/Shorts), 4x5 = 1080×1350 (feed), 1x1, 16x9 = 1920×1080 (YouTube).

## Procedimento
1. Ordem da decupagem → `juntar`. 2. Legendas (sempre: maioria assiste sem som). 3. Áudio. 4. `qualidade.py`.
5. Exportar uma versão por destino (não reaproveite 16:9 cortado sem revisar os textos).

## Critérios de qualidade
Sem tela preta acidental, legendas dentro da área segura (margem inferior), música abaixo da voz,
volume -14 LUFS ±2, duração do destino. Trilha e narração com direito de uso comprovado.

## Recuperação
Erro de fonte nas legendas → instale DejaVu/Arial ou troque `FontName`. Clipes com fps diferentes → o `juntar` já normaliza para 30 fps.
Arquivo sem áudio → o `juntar` cria silêncio automaticamente.
