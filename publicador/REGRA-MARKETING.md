# REGRA PERMANENTE E OBRIGATÓRIA DE MARKETING — PLANET-IA

Determinada pelo proprietário em 20/12/2026. Vale para Instagram, Facebook, TikTok, Reels, Stories, Feed,
carrosséis, vídeos e campanhas publicitárias, para todos os agentes (marketing, criação, copywriting,
produção audiovisual, planejamento e publicação automática). **Nenhuma publicação é aprovada sem atendê-la.**

**Mensagem comercial central:** "Tire uma foto de uma planta e descubra tudo sobre ela com o PLANET-IA."
**Slogan oficial:** "PLANET-IA — Tudo o que gostaria de saber sobre as plantas na palma da mão."

## Toda publicação deve
1. Apresentar claramente o PLANET-IA como **aplicativo de inteligência artificial para plantas**.
2. Destacar a **identificação e análise de plantas por fotografia** (o usuário fotografa e descobre).
3. Relacionar o assunto (educativo, curiosidade) às **funcionalidades do aplicativo**: espécie, características,
   cuidados, cultivo, possíveis doenças, pragas, toxicidade, propriedades e usos.
4. Mostrar o **nome e a identidade visual** do PLANET-IA.
5. **Convidar a experimentar gratuitamente.**
6. Levar ao **link validado da página de vendas**: https://planet.meuqi.ia.br (Instagram: "link na bio";
   Facebook: link clicável; Stories: chamada na arte com `cta_story.py`).
7. Mostrar regularmente o **aplicativo funcionando** (interface, captura da foto, resultado da análise).
8. Variar textos e chamadas; nada de publicação genérica que pareça página comum de jardinagem.

## Nunca
- Promessa médica, cura, uso como remédio, diagnóstico garantido ou "100%".
- Afirmar que uma planta é segura para consumo, ou comestível, só pela fotografia.
- Citar fornecedores, modelos de IA, hospedagem ou tecnologia interna.
- Preço, promoção ou plano que não esteja aprovado pelo proprietário.

## Programação
- 10 conteúdos por dia, respeitando o formato de cada rede (referência: 5 Stories, 3 Reels, 2 Feeds:
  08:00, 09:00, 10:30, 12:00, 13:30, 15:00, 16:30, 18:00, 19:30, 21:00).
- **Autorização permanente (proprietário, 20/12/2026):** conteúdos orgânicos dentro da estratégia aprovada
  podem entrar na fila com `"aprovada": true` sem aprovação individual diária, desde que passem por todas as
  verificações obrigatórias (`validar`: link, regra do aplicativo, dimensões; revisão de texto botânico e de
  toxicidade; regras das plataformas) e registrem em `"aprovacao"` a origem: `"autorização permanente 20/12/2026"`.
- Continuam exigindo aprovação expressa: mídia paga, preços/promoções/planos não aprovados, parcerias
  remuneradas, conteúdo sobre saúde/consumo além do alerta de toxicidade, e qualquer rede ainda não conectada.

## Conferência automática (publicar.py → `regra_marketing`, peças com data a partir de 20/12/2026)
- Feed e Reel: as legendas do Instagram e do Facebook precisam citar PLANET-IA, "aplicativo" ou "app", "foto" e
  "grátis/gratuito"; o texto não pode ter promessa médica, de diagnóstico ou de segurança para consumo.
- Story: a arte é conferida na revisão humana, que registra `"regra_marketing": true` no `peca.json`.
- Testes offline: `python3 publicador/testar_regra.py`.
