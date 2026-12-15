---
name: direcao-cinematografica
description: Direção cinematográfica para vídeos de IA - conceito visual, decupagem (lista de planos), linguagem de câmera, luz, cor, ritmo e continuidade entre cenas geradas separadamente, respeitando a identidade visual aprovada. Use antes de gerar ou editar qualquer vídeo.
---

# Direção cinematográfica

## Entradas
Roteiro aprovado (skill `roteiro-comercial`), destino (Reels/TikTok/Shorts/feed/YouTube), identidade visual
(cores, fontes, logotipo, materiais oficiais aprovados) e restrições (o que não pode mudar).

## Procedimento
1. **Conceito** em 1 frase (sensação + promessa visual) e referência de estilo (documental, comercial clean, 3D...).
2. **Paleta e luz** fixas para todo o filme (ex.: verde da marca + luz dourada); repita os mesmos termos em todos os prompts.
3. **Decupagem** (tabela): nº · duração · plano · ação · câmera · fonte (Wan t2v / Wan i2v / tela real / cartela) · texto na tela · áudio.
4. **Continuidade**: mesma descrição do sujeito e do cenário em todas as cenas; sementes registradas; evite que a IA "invente" o produto: telas e logotipos vêm de material real.
5. **Ritmo**: gancho em até 2 s; cortes de 1,5–3 s em vídeos curtos; chamada final clara de 2–3 s.
6. Entregar a decupagem ao `especialista-video-ia` (geração) e ao `editor-audiovisual` (montagem).

## Exemplo de decupagem (Reels 20 s)
| # | s | Plano | Fonte | Texto |
|---|---|---|---|---|
| 1 | 2 | close na dor do público | Wan t2v | pergunta-gancho |
| 2 | 4 | tela real do produto | ffmpeg Ken Burns | benefício 1 |
| 3 | 4 | resultado/emoção | Wan i2v | benefício 2 |
| 4 | 3 | prova (depoimento real autorizado ou número verificável) | material real | — |
| 5 | 3 | logotipo + chamada | cartela | CTA |

## Critérios de qualidade
Gancho claro sem som, leitura no celular (texto ≥ 5% da altura), identidade preservada, nada enganoso
(cena gerada por IA não pode passar por depoimento ou resultado real).

## Recuperação
Cena gerada não convence → substitua por material real ou cartela. Inconsistência entre cenas → regenere com o mesmo bloco de descrição e outra semente.
