---
name: video-texto
description: Escrever prompts de texto para vídeo (t2v) eficazes para o Wan 2.2 - estrutura de cena, câmera, luz, movimento, estilo e prompt negativo, com variações controladas. Use ao transformar um roteiro/decupagem em prompts de geração.
---

# Texto → vídeo (prompts para Wan 2.2)

## Estrutura do prompt (uma cena por geração, 5 s no 5B)
`[enquadramento] + [sujeito e ação] + [ambiente] + [luz/horário] + [movimento de câmera] + [estilo/textura] + [ritmo]`
- Enquadramento: plano geral / médio / close / detalhe; ângulo (baixo, alto, nível dos olhos).
- Ação: verbos concretos, uma ação principal. Evite listas de eventos (o modelo mistura).
- Câmera: "travelling lento para a frente", "câmera fixa", "pan suave da esquerda para a direita", "órbita lenta".
- Luz: "luz dourada lateral do amanhecer", "luz suave de janela", "contraluz".
- Estilo: "realista documental", "comercial clean", "macro", "animação 3D estilizada".
Inglês ou chinês tendem a ser mais estáveis no Wan; mantenha o texto da tela fora do prompt (entra na edição).

## Prompt negativo
O `wan.py` usa o negativo do modelo oficial (deformações, texto, baixa qualidade). Acrescente o que for
específico ("logotipos", "pessoas ao fundo") com `--negativo`.

## Parâmetros
`--semente` fixa para comparar variações; `--cfg 4–6` (mais alto = mais literal, menos natural);
`--passos 20` (mais passos = mais tempo, ganho pequeno).

## Exemplos
- Produto: "Close-up of a small smart greenhouse on a kitchen counter, soft morning window light, water droplets on basil leaves, slow push-in camera, clean commercial look, shallow depth of field".
- Abertura: "Wide aerial shot slowly descending over green farmland at sunrise, mist, cinematic, smooth motion".

## Critérios de qualidade
Prompt com ≤ 60 palavras, uma ação, câmera explícita, coerente com a decupagem; 2–3 variações por cena
com sementes registradas; escolher pela revisão de qualidade, não pela primeira saída.

## Recuperação
Movimento caótico → reduza ações e peça "câmera fixa". Aparência de plástico → "realistic, natural skin/texture".
Texto ilegível na imagem → remova menções a letreiros. Não converge → troque a semente antes de reescrever.
