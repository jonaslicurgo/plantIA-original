# Ferramentas para produzir peças no posicionamento de aplicativo

Sem serviços externos e sem créditos. Rode numa pasta de trabalho vazia (as capturas ficam nela):

1. `python3 <repo>/publicador/ferramentas/app_demo.py &` — sobe o app local na porta 8010; a análise da foto usa
   um resultado de demonstração (jiboia); a ficha botânica vem do banco botânico real do app.
2. Converta a foto aprovada da planta para `jiboia.jpg` e rode `node <repo>/publicador/ferramentas/capturar.js`
   — gera 01_inicio, 02_foto, 03_resultado, 04_ficha_full e 05_botanica_full (390×844 a 3×). Use e-mail de
   demonstração com domínio válido (ex.: example.com) e troque-o a cada execução.
3. `python3 <repo>/publicador/ferramentas/gerar.py SAIDA` — monta artes, Stories (com `cta_story.py`) e Reels
   (H.264 9:16) a partir de `pecas_20_12.py` (copie e edite para cada dia). Peças saem com `"aprovada": false`.
4. Revise pela regra (`../REGRA-MARKETING.md`), rode `python3 publicador/testar_regra.py` e copie para `fila/AAAA-MM-DD/`.

Observação: `gerar.py` usa imagens aprovadas da página de vendas (`pagina-vendas/site/assets/planta-jiboia.webp` e
`cenas/cena-trilha.webp`), que ficam no branch `planet-ia-desenvolvimento`; copie-as para o mesmo caminho antes de gerar.
