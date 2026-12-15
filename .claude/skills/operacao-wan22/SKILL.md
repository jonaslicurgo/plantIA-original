---
name: operacao-wan22
description: Operar o Wan 2.2 (Alibaba, Apache 2.0) para gerar vídeo local e gratuito via ComfyUI - diagnóstico de equipamento, escolha do perfil (TI2V-5B 720p/reduzido, A14B), parâmetros, semente, manifesto e limites. Use antes de qualquer geração de vídeo com IA local.
---

# Operação do Wan 2.2

Ferramenta: `.claude/central/audiovisual/wan.py` (biblioteca padrão; fala só com ComfyUI em 127.0.0.1).

## 1. Diagnóstico (sempre primeiro, na máquina que vai gerar)
`python .claude/central/audiovisual/wan.py diagnostico` → SO, CPU, RAM, GPU/VRAM, CUDA, disco, PyTorch,
ffmpeg, ComfyUI e **perfil recomendado**. No Windows sem Python: `central.ps1 diagnostico-video`.
Atenção: rodar no ambiente remoto do Claude mede o servidor remoto, **não** o computador do proprietário.

## 2. Perfis (fonte: README oficial e modelo oficial do ComfyUI)
| Perfil | VRAM | Saída | Situação |
|---|---|---|---|
| `ti2v-5b-720p` | ≥ 24 GB (ex.: RTX 4090) | 1280×704, 121 quadros, 24 fps (~5 s) | verificado oficialmente |
| `ti2v-5b-reduzido` | 12–23 GB | 832×480, 81 quadros (~3,4 s) | **não verificado**: teste com `--quadros 25` antes |
| `a14b-720p` | ≥ 80 GB | 1280×720 | oficial; workflow próprio do ComfyUI |
| `sem-geracao-local` | < 12 GB / sem NVIDIA | — | use `animacao-imagem` (ffmpeg) ou Higgsfield (créditos já pagos, envio manual) |
Modelos do 5B (~17 GB): `wan.py modelos` lista o que falta e de onde baixar. Exija ≥ 40 GB livres.

## 3. Gerar
- Texto → vídeo: `wan.py gerar t2v --prompt "..." --esperar --saida saidas-video`
- Imagem → vídeo: `wan.py gerar i2v --imagem quadro.png --prompt "..." --esperar`
- Só montar o workflow (sem gerar): `wan.py workflow t2v --prompt "..." > wf.json`
Parâmetros: `--passos 20` · `--cfg 5` · `--semente N` (repetível) · `--quadros 4n+1` · largura/altura múltiplos de 32.
Cada geração grava `<prompt_id>.json` com prompt, semente, parâmetros, versão do ComfyUI e sha256 do vídeo.

## Exemplo
`wan.py gerar t2v --perfil ti2v-5b-720p --semente 42 --prompt "Plano médio, câmera lenta se aproximando de uma estufa doméstica ao amanhecer, luz dourada lateral, gotas nas folhas, estilo documental realista" --esperar`

## Critérios de qualidade
Sem deformações de mãos/rostos, movimento coerente, sem texto ilegível gerado pela IA (texto entra na edição),
duração e proporção do destino. Depois: `controle-qualidade-audiovisual`.

## Recuperação de falhas
- `node_errors` → nome de modelo errado: `wan.py modelos`.
- Falta de memória (OOM) → perfil reduzido, menos quadros, feche outros programas; ComfyUI com `--lowvram`.
- Tempo esgotado → a geração continua no ComfyUI; consulte `wan.py status` e o histórico pelo `prompt_id`.
- Resultado ruim → mude 1 variável por vez (prompt, semente, cfg) e registre no manifesto.

## Limites
Licença Apache 2.0 (o conteúdo gerado é do usuário, que responde pelo uso). Não gere pessoas reais
identificáveis, marcas de terceiros ou alegações enganosas. GPU na nuvem tem custo → só com aprovação.
