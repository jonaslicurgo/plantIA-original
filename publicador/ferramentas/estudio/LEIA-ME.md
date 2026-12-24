# Estúdio PLANET-IA (substitui o molde único de `gerar.py`)

**Diagnóstico (24/12/2026).** 60 das 70 peças de 20 a 25/12 saíram de um molde só, `gerar.py`:
- o mesmo fundo verde-escuro e o mesmo cabeçalho;
- o mesmo celular com a tela da jiboia e o mesmo botão;
- 4 fotos recicladas.

`gerar.py` fica preservado, mas não deve ser usado em produção nova.

## Como funciona
- `identidade.py`:
  - 12 paletas, nenhuma com o fundo verde-escuro antigo;
  - 10 pares de fontes livres (OFL-1.1);
  - 8 layouts de peça: revista, mosaico, tela_diagonal, polaroid, ficha_zoom, tipografico, passos_tela e enquete;
  - 3 cenas de Reels.
- `estudio.py LOTE SAIDA --repo … --telas … --fontes …`:
  - renderiza HTML com o navegador;
  - fotos **só** do banco botânico do app, com o crédito e a licença lidos do catálogo;
  - Reels em H.264 9:16, 30 qps, sem áudio;
  - toda peça sai com `"aprovada": false`.
- `variedade.py SAIDA --historico ../../fila --prancha prancha.jpg`: barra o lote (código 1) quando:
  - repete paleta, par de fontes, foto ou layout;
  - tem duas peças parecidas demais, medido por estrutura e cor;
  - tem uma peça parecida demais com o que já foi publicado.
- Telas reais:
  - rodam com `app_demo.py`, com o app local em 127.0.0.1, sem serviço externo;
  - a captura é feita com Playwright, nas páginas `/enciclopedia/especies/<id>` e `/`.
- Fontes: `npm i @fontsource/{fraunces,dm-serif-display,space-grotesk,bricolage-grotesque,caveat,archivo-black,playfair-display,ibm-plex-mono,syne}`.

## Automação futura
1. O lote é um JSON: dá para gerá-lo por calendário ou rotação.
2. Rode o `variedade.py` como portão obrigatório antes de qualquer cópia para `fila/`.
3. Copiar para a fila e publicar continuam sendo passos **manuais**, depois da aprovação expressa do proprietário.
4. As tarefas agendadas do publicador seguem desligadas.
