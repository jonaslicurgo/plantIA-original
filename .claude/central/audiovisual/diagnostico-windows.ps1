<#
  Diagnóstico de equipamento para vídeo com IA (Wan 2.2 / ComfyUI) no Windows.
  SOMENTE LEITURA: não instala, não baixa, não altera nada, não pede administrador, não envia dados.
  Uso:  powershell -ExecutionPolicy Bypass -File diagnostico-windows.ps1 [-Json] [-Pasta D:\IA]
  Resultado: resumo na tela e, com -Json, um arquivo diagnostico-video.json na pasta atual
  (não contém senhas nem dados pessoais; revise antes de compartilhar).
#>
param([switch]$Json, [string]$Pasta = (Get-Location).Path)
$ErrorActionPreference = "SilentlyContinue"

$so   = Get-CimInstance Win32_OperatingSystem
$cpu  = Get-CimInstance Win32_Processor | Select-Object -First 1
$ramGB = [math]::Round(($so.TotalVisibleMemorySize * 1KB) / 1GB, 1)

# GPU: Win32_VideoController.AdapterRAM é limitado a 4 GB, por isso a VRAM vem do nvidia-smi quando existir.
$gpus = @()
$smi = Get-Command nvidia-smi -ErrorAction SilentlyContinue
if (-not $smi -and (Test-Path "$env:SystemRoot\System32\nvidia-smi.exe")) { $smi = Get-Item "$env:SystemRoot\System32\nvidia-smi.exe" }
$cuda = $null
if ($smi) {
  $linhas = & $smi.Source --query-gpu=name,memory.total,driver_version --format=csv,noheader,nounits 2>$null
  foreach ($l in $linhas) {
    $p = $l -split ',\s*'
    if ($p.Count -ge 3) { $gpus += [pscustomobject]@{ nome = $p[0]; vram_gb = [math]::Round([double]$p[1] / 1024, 1); driver = $p[2]; fonte = "nvidia-smi" } }
  }
  $cab = (& $smi.Source 2>$null) -join "`n"
  if ($cab -match 'CUDA Version:\s*([\d.]+)') { $cuda = $Matches[1] }
}
if ($gpus.Count -eq 0) {
  foreach ($v in Get-CimInstance Win32_VideoController) {
    $gpus += [pscustomobject]@{ nome = $v.Name; vram_gb = [math]::Round($v.AdapterRAM / 1GB, 1); driver = $v.DriverVersion; fonte = "Win32 (VRAM pode aparecer menor que a real)" }
  }
}
$nvidia = $gpus | Where-Object { $_.nome -match 'NVIDIA' }
$vram = 0; if ($nvidia) { $vram = ($nvidia | Measure-Object vram_gb -Maximum).Maximum }

$unidade = (Resolve-Path $Pasta).Path.Substring(0,1)
$disco = Get-PSDrive -Name $unidade
$livreGB = [math]::Round($disco.Free / 1GB, 1)

function Versao($cmd, $arg) { $c = Get-Command $cmd -ErrorAction SilentlyContinue; if ($c) { (& $c.Source $arg 2>&1 | Select-Object -First 1) -as [string] } else { $null } }
$python = Versao "python" "--version"
$ffmpeg = Versao "ffmpeg" "-version"
$torch = $null
if ($python) { $torch = (& python -c "import torch;print(torch.__version__, torch.cuda.is_available())" 2>$null) -as [string] }
$comfy = $false
try { $r = Invoke-WebRequest -Uri "http://127.0.0.1:8188/system_stats" -UseBasicParsing -TimeoutSec 3; $comfy = ($r.StatusCode -eq 200) } catch {}

# Perfil (mesmas regras de wan.py: README oficial do Wan 2.2 e modelo oficial do ComfyUI)
if ($vram -ge 80)     { $perfil = "a14b-720p";        $nota = "GPU de 80 GB: A14B possível (workflow oficial do ComfyUI)." }
elseif ($vram -ge 24) { $perfil = "ti2v-5b-720p";     $nota = "TI2V-5B em 1280x704, 24 fps (verificado oficialmente para 24 GB)." }
elseif ($vram -ge 12) { $perfil = "ti2v-5b-reduzido"; $nota = "TI2V-5B em 832x480 - NÃO verificado oficialmente; faça um teste curto." }
else                  { $perfil = "sem-geracao-local"; $nota = "Sem GPU NVIDIA com 12 GB+: use animação de imagem com ffmpeg ou Higgsfield (créditos já pagos)." }
$alertas = @()
if ($perfil -ne "sem-geracao-local" -and $livreGB -lt 40) { $alertas += "Pouco espaço em ${unidade}: ($livreGB GB). São necessários ~17 GB de modelos + ~15 GB do ComfyUI; recomendado 40 GB livres." }
if ($perfil -ne "sem-geracao-local" -and $ramGB -lt 16) { $alertas += "Menos de 16 GB de RAM: o descarregamento de memória pode falhar." }
if ($nvidia -and -not $cuda) { $alertas += "Driver NVIDIA sem CUDA detectado: atualize o driver (site da NVIDIA ou GeForce Experience)." }

$d = [ordered]@{
  coletado_em = (Get-Date).ToString("s"); so = "$($so.Caption) $($so.Version) ($($so.OSArchitecture))"
  cpu = $cpu.Name; nucleos = $cpu.NumberOfCores; ram_gb = $ramGB; gpus = $gpus; cuda_driver = $cuda
  disco = "${unidade}:"; disco_livre_gb = $livreGB; python = $python; ffmpeg = [bool]$ffmpeg; torch = $torch; comfyui_local = $comfy
  recomendacao = [ordered]@{ perfil = $perfil; vram_gb = $vram; nota = $nota; alertas = $alertas }
}
"SO: $($d.so)"; "CPU: $($d.cpu) ($($d.nucleos) núcleos) · RAM: $ramGB GB · livre em ${unidade}: $livreGB GB"
"GPU: " + (($gpus | ForEach-Object { "$($_.nome) $($_.vram_gb) GB" }) -join ", ") + " · CUDA: $(if ($cuda) { $cuda } else { '-' })"
"Python: $(if ($python) { $python } else { 'não encontrado' }) · PyTorch: $(if ($torch) { $torch } else { '-' }) · ffmpeg: $(if ($ffmpeg) { 'sim' } else { 'não' }) · ComfyUI em 127.0.0.1:8188: $(if ($comfy) { 'ativo' } else { 'não' })"
"Perfil recomendado: $perfil - $nota"
foreach ($a in $alertas) { "ALERTA: $a" }
if ($Json) { $d | ConvertTo-Json -Depth 5 | Out-File -Encoding utf8 "diagnostico-video.json"; "gravado: diagnostico-video.json" }
