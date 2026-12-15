---
name: otimizacao-recursos
description: Otimização de recursos computacionais e de custo - escolher entre execução local gratuita, créditos já pagos e serviços pagos; dimensionar VRAM/RAM/disco; reduzir tokens, tempo de GPU e retrabalho; impedir gastos sem autorização. Use ao planejar gerações pesadas, missões grandes ou qualquer coisa que consuma cota.
---

# Otimização de recursos

## Ordem de preferência (sempre)
1. Local e gratuito (ffmpeg, Wan 2.2 em GPU própria, scripts). 2. Créditos já pagos (assinaturas existentes).
3. Pago novo → **só com aprovação expressa** (tarefa com `--aprovacao`), com estimativa em R$.

## Vídeo
- Diagnóstico antes de baixar modelos (`wan.py diagnostico`): VRAM define o perfil; disco ≥ 40 GB livres.
- Teste curto primeiro (`--quadros 25`, 832×480) e só então a versão final.
- Gere 2–3 variações por cena, não 10. Reaproveite sementes boas.
- Sem GPU adequada: animação de imagem com ffmpeg (custo zero) em vez de forçar CPU.

## Tokens (agentes)
- `missao.sh estimar` antes de missões grandes; menor time útil; haiku para tarefas mecânicas, sonnet padrão, opus só para arquitetura/segurança/decisões.
- Cache de pesquisas (`missao.sh cache`), leitura de trechos, resultados resumidos entre agentes.
- Orçamento por missão (`--orcamento-tokens`): o quadro para com segurança ao atingir.

## Exemplo
Missão "3 Reels": sem GPU → 0 gerações Wan; 6 cenas com ffmpeg + 2 telas reais; 4 agentes (2 sonnet, 1 haiku, 1 opus) ≈ estimativa do quadro.

## Critérios
Toda recomendação traz: custo em R$ (0 quando local), tempo estimado, alternativa gratuita e o que exige aprovação.

## Recuperação
Estouro de memória → perfil menor; cota de IA perto do fim → pausar e reportar, nunca comprar créditos.
