---
name: controle-qualidade-audiovisual
description: Auditoria de qualidade de vídeos antes da entrega - medição técnica automática (resolução, proporção, duração, fps, codecs, volume LUFS, picos, telas pretas, congelamentos, silêncio) e checklist humano de marca, texto, alegações, direitos e acessibilidade. Use antes de entregar ou publicar qualquer vídeo.
---

# Controle de qualidade audiovisual

## 1. Técnico (automático)
`python .claude/central/audiovisual/qualidade.py video.mp4 --destino reels|tiktok|shorts|feed|youtube [--json]`
Código 0 = aprovado, 1 = reprovado (falhas listadas), 2 = arquivo ilegível. Alertas exigem decisão humana.

## 2. Conteúdo (checklist do auditor)
- [ ] Identidade visual: cores, logotipo e fontes iguais ao material oficial aprovado.
- [ ] Texto na tela sem erro de ortografia, legível no celular, dentro da área segura.
- [ ] Legendas sincronizadas e no idioma do público.
- [ ] Alegações verificáveis (fonte anotada); nenhuma cena de IA apresentada como real (depoimento, resultado).
- [ ] Sem pessoas reais identificáveis, marcas de terceiros ou música sem licença.
- [ ] Gancho em ≤ 2 s e CTA claro e único.
- [ ] Manifesto de geração (semente/parâmetros) guardado para cenas de IA.
- [ ] Regras da plataforma de anúncios respeitadas (saúde, finanças, antes/depois).

## Saída
Parecer: APROVADO / APROVADO COM RESSALVAS / REPROVADO + lista de correções com minuto:segundo.

## Exemplo
`qualidade.py reels-v2.mp4 --destino reels` → "REPROVA: proporção 1920x1080 não é 9:16" → reenquadrar com `editar.py formatar`.

## Recuperação
Reprovado → devolve ao `editor-audiovisual` com as correções; 2 reprovações seguidas → escalar ao `diretor-cinema-ia`.
