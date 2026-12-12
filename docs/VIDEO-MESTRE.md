# Vídeo-mestre aprovado do PLANET-IA

> Regra permanente: este conteúdo audiovisual aprovado **não pode ser modificado, recortado, reeditado, substituído
> ou regenerado** sem autorização expressa do proprietário. Isso inclui sobreposições, capturas de tela,
> imagens de celular, fotografias, novas transições, efeitos, alteração de voz, falas, aparência ou duração.

## Identificação

| Arquivo | Tamanho | Duração | Resolução | Quadros | SHA-256 |
|---|---|---|---|---|---|
| `pagina-vendas/site/videos/planet-ia-br-1080.mp4` | 10.180.704 bytes | 32,6 s | 1080×1920, 30 qps, H.264 + AAC | 978 | `1a4566e627e1971cc74b5f2c21d6bf57bd9043d2971c6cf98460544ea1d46e2a` |
| `pagina-vendas/site/videos/planet-ia-br-720.mp4` | 4.567.127 bytes | 32,6 s | 720×1280, 30 qps, H.264 + AAC | 978 | `5a48d85595bcb5bc803a401a8625a7ce5afd851489c0fe5d2322f686bf386fcf` |

**Origem:** filme aprovado pelo proprietário e publicado na página de vendas aprovada (artefato da página de vendas,
listagem de arquivos com estes mesmos hashes). As legendas `planet-ia-<idioma>.vtt` (12 idiomas) seguem a linha
do tempo deste filme.

## Histórico do incidente (dezembro/2026)

- Uma edição não autorizada substituiu o trecho de **20,40 s a 22,17 s** por uma captura do aplicativo
  (SHA-256 da versão incorreta 1080p: `eac095fe…cbb1`; 720p: `b782aeb6…6f88`).
- Em 12/12/2026 os arquivos foram restaurados byte a byte a partir do original. As versões incorretas
  foram preservadas fora do repositório apenas como registro, sem uso público.
- Os cortes de 32 s da campanha (`campanha/videos/planet-ia-32s-*`) foram regenerados a partir do original
  com os mesmos parâmetros aprovados. Os cortes de 18 s não continham o trecho e não foram alterados.

## Proteções

1. `tests/test_video_master.py` confere tamanho e SHA-256 a cada execução da suíte. Se falhar, a publicação é interrompida.
2. Antes de qualquer publicação, `python -m unittest discover -s tests` deve passar.
3. Qualquer alteração autorizada exige: autorização expressa por escrito, cópia do original preservada, novo
   registro nesta tabela e atualização do teste.
