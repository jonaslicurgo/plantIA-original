<#
  Guia seguro de preparação do ComfyUI + Wan 2.2 TI2V-5B no Windows.
  Por padrão SÓ VERIFICA e mostra os próximos passos. Baixa os modelos (~17 GB, gratuitos, Hugging Face oficial)
  apenas com -BaixarModelos e confirmação digitada. Nunca instala nós personalizados, nunca abre a rede
  (ComfyUI fica em 127.0.0.1), não pede administrador e não contrata nada.
  Uso:  powershell -ExecutionPolicy Bypass -File preparar-comfyui-windows.ps1 [-ComfyDir C:\caminho\ComfyUI] [-BaixarModelos]
#>
param([string]$ComfyDir = "", [switch]$BaixarModelos)
$ErrorActionPreference = "Stop"
$modelos = @(
  @{ pasta = "diffusion_models"; arquivo = "wan2.2_ti2v_5B_fp16.safetensors"; gb = 9.31; url = "https://huggingface.co/Comfy-Org/Wan_2.2_ComfyUI_Repackaged/resolve/main/split_files/diffusion_models/wan2.2_ti2v_5B_fp16.safetensors" },
  @{ pasta = "text_encoders";    arquivo = "umt5_xxl_fp8_e4m3fn_scaled.safetensors"; gb = 6.27; url = "https://huggingface.co/Comfy-Org/Wan_2.1_ComfyUI_repackaged/resolve/main/split_files/text_encoders/umt5_xxl_fp8_e4m3fn_scaled.safetensors" },
  @{ pasta = "vae";              arquivo = "wan2.2_vae.safetensors"; gb = 1.31; url = "https://huggingface.co/Comfy-Org/Wan_2.2_ComfyUI_Repackaged/resolve/main/split_files/vae/wan2.2_vae.safetensors" }
)
"1) Diagnóstico do equipamento:"
& (Join-Path $PSScriptRoot "diagnostico-windows.ps1")
""
if (-not $ComfyDir) {
  "2) ComfyUI ainda não informado. Instalação recomendada (oficial, gratuita):"
  "   - Comfy Desktop: https://www.comfy.org/download  (instalador para Windows com GPU NVIDIA)"
  "   - ou ComfyUI Windows Portable: https://github.com/comfyanonymous/ComfyUI/releases"
  "   Depois rode de novo com -ComfyDir apontando para a pasta que contém 'models'."
  "   Segurança: NÃO instale ComfyUI-Manager nem nós personalizados para o Wan 2.2 (o workflow da central usa só nós nativos)."
  "   NÃO use --listen 0.0.0.0. O padrão (127.0.0.1) é o correto."
  exit 0
}
$models = Join-Path $ComfyDir "models"
if (-not (Test-Path $models)) { Write-Error "Pasta de modelos não encontrada: $models"; exit 1 }
"2) Modelos em $models :"
$faltam = @()
foreach ($m in $modelos) {
  $alvo = Join-Path (Join-Path $models $m.pasta) $m.arquivo
  if (Test-Path $alvo) { "   ok     $($m.pasta)\$($m.arquivo)" } else { "   FALTA  $($m.pasta)\$($m.arquivo) ($($m.gb) GB)"; $faltam += $m }
}
if ($faltam.Count -eq 0) { "3) Tudo pronto. Abra o ComfyUI e rode: python wan.py modelos  e depois um teste curto: python wan.py gerar t2v --perfil ti2v-5b-reduzido --quadros 25 --prompt ""teste"" --esperar"; exit 0 }
$total = ($faltam | Measure-Object -Property gb -Sum).Sum
$livre = [math]::Round((Get-PSDrive -Name (Resolve-Path $models).Path.Substring(0,1)).Free / 1GB, 1)
"   Total a baixar: $total GB · livre: $livre GB"
if (-not $BaixarModelos) { "3) Para baixar (gratuito, ~$total GB), rode de novo com -BaixarModelos."; exit 0 }
if ($livre -lt ($total + 10)) { Write-Error "Espaço insuficiente: são necessários $total GB + 10 GB de folga."; exit 1 }
$ok = Read-Host "Baixar $total GB do Hugging Face oficial (Comfy-Org) para $models ? Digite SIM para confirmar"
if ($ok -ne "SIM") { "Cancelado."; exit 0 }
foreach ($m in $faltam) {
  $dir = Join-Path $models $m.pasta; New-Item -ItemType Directory -Force -Path $dir | Out-Null
  $alvo = Join-Path $dir $m.arquivo; $tmp = "$alvo.parcial"
  "baixando $($m.arquivo) ..."
  Start-BitsTransfer -Source $m.url -Destination $tmp -DisplayName $m.arquivo
  Move-Item -Force $tmp $alvo
}
"Concluído. Reinicie o ComfyUI e rode: python wan.py modelos"
