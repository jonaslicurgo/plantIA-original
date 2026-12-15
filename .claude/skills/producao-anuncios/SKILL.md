---
name: producao-anuncios
description: Produção de anúncios em vídeo e imagem para Meta, TikTok e Google/YouTube - do briefing às variações para teste A/B, especificações por posicionamento, nomenclatura, conformidade e entrega pronta para o gestor de tráfego, sem publicar nem gastar. Use ao criar criativos de campanha.
---

# Produção de anúncios

## Fluxo
Pesquisa → Estratégia → Copy → Roteiro → Direção → Geração → Edição → Auditoria → Entrega.
Responsáveis: pesquisador-mercado → diretor-marketing → copywriter → roteirista → diretor-cinema-ia →
especialista-video-ia → editor-audiovisual → auditor-final-entregas → gestor de tráfego do canal.

## Especificações (confira na central de ajuda da plataforma antes de produzir — mudam com frequência)
| Posicionamento | Proporção | Resolução | Duração recomendada |
|---|---|---|---|
| Reels / Stories / TikTok / Shorts | 9:16 | 1080×1920 | 9–30 s |
| Feed Facebook/Instagram | 4:5 ou 1:1 | 1080×1350 | 6–30 s |
| YouTube in-stream | 16:9 | 1920×1080 | 15–30 s |

## Matriz de variações (A/B)
Varie **uma** coisa por vez: 3 ganchos × 1 corpo × 2 CTAs = 6 criativos. Nome:
`PROJETO_CANAL_FORMATO_GANCHO-X_CTA-Y_v1` (ex.: `prod_meta_9x16_gA_c1_v1`).

## Regras
- Nada é publicado nem impulsionado pelos agentes: a entrega é um pacote (vídeos, textos, títulos, públicos sugeridos e orçamento proposto) para aprovação do proprietário.
- Políticas de anúncios: sem promessas de resultado garantido, sem antes/depois enganoso, sem atributos pessoais ("você que está endividado...").
- Reutilize os materiais aprovados; não altere vídeo/arte oficial publicado.

## Exemplo de entrega
`entregas/2026-12/campanha-x/` com `criativos/*.mp4`, `textos.md` (título, texto principal, descrição por variação), `relatorio-qualidade.json` e `plano-teste.md` (hipótese, métrica, orçamento proposto **não executado**).

## Critérios de qualidade
Todas as variações passam no `qualidade.py`, conformidade revisada, hipótese de teste escrita, custo previsto informado.

## Recuperação
Reprovado por política → reescrever o gancho; criativo fraco no teste → nova variação de gancho, não de corpo.
