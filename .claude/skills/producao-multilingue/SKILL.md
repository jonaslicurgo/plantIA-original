---
name: producao-multilingue
description: Produção multilíngue de vídeos e textos - adaptação cultural (não só tradução), legendas SRT por idioma, narração, unidades, moedas, regras de anúncios por país e revisão nativa. Use ao levar um conteúdo para outros idiomas ou países.
---

# Produção multilíngue

## Procedimento
1. **Glossário** do produto por idioma (termos que não se traduzem, nome da marca, tom de voz).
2. **Transcriação** do roteiro: adapte gancho, exemplos, humor, moeda, medidas e datas ao país.
3. **Legendas**: um `.srt` por idioma (`legendas.pt-BR.srt`, `legendas.en.srt`, `legendas.es.srt`); máx. 42 caracteres por linha, 2 linhas, 1–6 s por legenda.
4. **Texto na tela**: refaça as cartelas (não sobreponha tradução em arte com texto embutido).
5. **Narração**: nova gravação ou voz sintética com licença comercial; mantenha a duração (textos em alemão/espanhol ficam ~20% mais longos).
6. **Conformidade local**: regras de anúncios e proteção ao consumidor do país; preço e meios de pagamento locais.
7. **Revisão** por falante nativo antes de publicar (registre quem revisou).

## Exemplo
`editar.py legendar video.mp4 legendas.es.srt video-es.mp4` e `qualidade.py video-es.mp4 --destino reels`.

## Critérios de qualidade
Sem tradução literal estranha, legendas sincronizadas, preço/moeda corretos, CTA no idioma e revisão nativa registrada.

## Recuperação
Legenda dessincronizada → ajuste o tempo no SRT, não o vídeo. Texto maior que a tela → resuma, não reduza a fonte abaixo de 14.
