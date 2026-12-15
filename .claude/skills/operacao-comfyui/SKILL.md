---
name: operacao-comfyui
description: Instalar, configurar e operar o ComfyUI com segurança (somente 127.0.0.1, sem nós personalizados não auditados), pastas de modelos, fila, API e diagnóstico de erros. Use ao preparar ou depurar o ambiente de geração de vídeo local.
---

# Operação do ComfyUI (GPL-3.0)

## Instalação (no computador do proprietário)
- Windows/macOS: **Comfy Desktop** (instalador oficial, recomendado) ou Windows Portable (GPU NVIDIA).
  Guia passo a passo: `.claude/central/audiovisual/preparar-comfyui-windows.ps1` (só verifica e orienta;
  downloads apenas com confirmação). Linux: `git clone` oficial + `pip install -r requirements.txt` em venv.
- Modelos do Wan 2.2 TI2V-5B: `models/diffusion_models/wan2.2_ti2v_5B_fp16.safetensors` (9,31 GB),
  `models/text_encoders/umt5_xxl_fp8_e4m3fn_scaled.safetensors` (6,27 GB), `models/vae/wan2.2_vae.safetensors` (1,31 GB).
  Fonte: huggingface.co/Comfy-Org (repackaged oficial).

## Regras de segurança
1. Escutar só em `127.0.0.1` (padrão). **Nunca** `--listen 0.0.0.0` nem expor a porta 8188 na internet/roteador.
2. Não instalar nós personalizados (custom nodes) nem o ComfyUI-Manager sem auditoria: são código executado com
   seus privilégios. O workflow da central usa só nós nativos (UNETLoader, CLIPLoader, VAELoader, ModelSamplingSD3,
   CLIPTextEncode, Wan22ImageToVideoLatent, KSampler, VAEDecode, CreateVideo, SaveVideo, LoadImage).
3. Baixar modelos só de fontes oficiais; preferir `.safetensors` (nunca `.ckpt`/`.pt` de origem desconhecida).
4. Atualizar o ComfyUI pelo mecanismo oficial; anotar a versão (`wan.py status`).

## Operação via API (o `wan.py` já faz)
`POST /prompt` (workflow em formato de API + `prompt_id`) → `GET /history/{id}` → `GET /view?filename=…&type=output`.
`POST /upload/image` para i2v · `GET /system_stats` (VRAM) · `GET /queue` · `POST /interrupt` para cancelar.

## Parâmetros úteis de inicialização
`--lowvram` (GPU pequena) · `--novram` · `--cpu` (só para testar; vídeo em CPU é inviável) · `--port 8188`.

## Exemplo de verificação
`python .claude/central/audiovisual/wan.py status` e `wan.py modelos` (código 2 = modelos faltando).

## Critérios de qualidade
Servidor local respondendo, modelos presentes, um teste curto (`--quadros 25`) concluído e o manifesto gerado.

## Recuperação
Porta ocupada → `--port 8189` e `CENTRAL_COMFYUI=http://127.0.0.1:8189`. Erro de CUDA → atualize o driver NVIDIA.
Workflow recusado → confira `node_errors`; nós "desconhecidos" indicam ComfyUI antigo (atualize).
