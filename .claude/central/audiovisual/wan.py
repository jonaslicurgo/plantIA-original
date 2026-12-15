#!/usr/bin/env python3
"""Adaptador da central para o Wan 2.2 via ComfyUI local (só 127.0.0.1). Biblioteca padrão apenas.

Comandos:
  diagnostico [--json] [--dir DIR]   equipamento (SO, CPU, RAM, GPU/VRAM, CUDA, disco, ffmpeg, ComfyUI) + perfil recomendado
  perfis                             perfis de geração e de onde vem cada limite
  workflow t2v|i2v --prompt TXT ...  imprime o workflow no formato de API do ComfyUI
  status                             estado do ComfyUI local (VRAM livre, fila)
  modelos                            confere se os arquivos de modelo do perfil estão instalados no ComfyUI
  gerar t2v|i2v --prompt TXT ...     envia ao ComfyUI, acompanha, baixa o vídeo e grava o manifesto (semente e parâmetros)

Fontes (verificadas em 14/12/2026):
  github.com/Wan-Video/Wan2.2 (Apache 2.0; TI2V-5B 1280x704 a 24 fps em GPU de 24 GB com descarregamento; A14B: 80 GB por GPU)
  github.com/Comfy-Org/workflow_templates templates/video_wan2_2_5B_ti2v.json (nós, arquivos de modelo e parâmetros)
  github.com/comfyanonymous/ComfyUI (GPL-3.0; API /prompt, /history, /view, /upload/image, /system_stats; escuta 127.0.0.1 por padrão)
"""
import argparse, datetime as dt, hashlib, json, os, platform, shutil, subprocess, sys, time, urllib.error, urllib.parse, urllib.request, uuid

SERVIDOR_PADRAO = os.environ.get("CENTRAL_COMFYUI", "http://127.0.0.1:8188")
NEGATIVO_PADRAO = ("色调艳丽，过曝，静态，细节模糊不清，字幕，风格，作品，画作，画面，静止，整体发灰，最差质量，低质量，JPEG压缩残留，丑陋的，残缺的，"
                   "多余的手指，画得不好的手部，画得不好的脸部，畸形的，毁容的，形态畸形的肢体，手指融合，静止不动的画面，杂乱的背景，三条腿，背景人很多，倒着走")  # do modelo oficial
MODELOS_5B = {"diffusion_models": "wan2.2_ti2v_5B_fp16.safetensors", "text_encoders": "umt5_xxl_fp8_e4m3fn_scaled.safetensors", "vae": "wan2.2_vae.safetensors"}
TAMANHOS_GB = {"wan2.2_ti2v_5B_fp16.safetensors": 9.31, "umt5_xxl_fp8_e4m3fn_scaled.safetensors": 6.27, "wan2.2_vae.safetensors": 1.31}
URLS = {
    "wan2.2_ti2v_5B_fp16.safetensors": "https://huggingface.co/Comfy-Org/Wan_2.2_ComfyUI_Repackaged/resolve/main/split_files/diffusion_models/wan2.2_ti2v_5B_fp16.safetensors",
    "umt5_xxl_fp8_e4m3fn_scaled.safetensors": "https://huggingface.co/Comfy-Org/Wan_2.1_ComfyUI_repackaged/resolve/main/split_files/text_encoders/umt5_xxl_fp8_e4m3fn_scaled.safetensors",
    "wan2.2_vae.safetensors": "https://huggingface.co/Comfy-Org/Wan_2.2_ComfyUI_Repackaged/resolve/main/split_files/vae/wan2.2_vae.safetensors",
}
# Perfis: o primeiro cujo requisito o equipamento cumpre é o recomendado.
PERFIS = [
    {"id": "a14b-720p", "vram_min_gb": 80, "modelo": "Wan2.2 T2V/I2V-A14B", "largura": 1280, "altura": 720, "quadros": 81, "fps": 16,
     "verificado": "README oficial: 80 GB de VRAM por GPU para 720p", "fluxo_central": False,
     "nota": "Disponível só com GPU de 80 GB. A central ainda não traz o workflow A14B; use o modelo oficial do ComfyUI."},
    {"id": "ti2v-5b-720p", "vram_min_gb": 24, "modelo": "Wan2.2 TI2V-5B", "largura": 1280, "altura": 704, "quadros": 121, "fps": 24,
     "verificado": "README oficial (24 GB, ex.: RTX 4090) e modelo oficial do ComfyUI (1280x704, 121 quadros, 24 fps)", "fluxo_central": True, "nota": "Qualidade máxima do 5B."},
    {"id": "ti2v-5b-reduzido", "vram_min_gb": 12, "modelo": "Wan2.2 TI2V-5B", "largura": 832, "altura": 480, "quadros": 81, "fps": 24,
     "verificado": "NÃO verificado oficialmente: depende do descarregamento automático de VRAM do ComfyUI; faça um teste curto antes de produzir", "fluxo_central": True,
     "nota": "Resolução e duração menores para caber em 12–23 GB. Teste com --quadros 25 primeiro."},
    {"id": "sem-geracao-local", "vram_min_gb": 0, "modelo": None, "largura": 0, "altura": 0, "quadros": 0, "fps": 0, "fluxo_central": False,
     "verificado": "Sem GPU NVIDIA com 12 GB ou mais", "nota": "Use os criativos locais gratuitos (imagem + movimento com ffmpeg) ou o Higgsfield pelos créditos já pagos da assinatura (envio manual). Alugar GPU na nuvem tem custo: só com autorização."},
]
ESPACO_MIN_GB = 40  # modelos 5B (~17 GB) + ComfyUI e dependências (~10-15 GB) + saídas


# ------------------------------------------------------------------ diagnóstico
def _cmd(args, timeout=20):
    try:
        r = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
        return r.stdout.strip() if r.returncode == 0 else None
    except (OSError, subprocess.SubprocessError):
        return None


def memoria_gb():
    try:
        if sys.platform.startswith("linux"):
            for l in open("/proc/meminfo"):
                if l.startswith("MemTotal:"):
                    return round(int(l.split()[1]) / 1024 / 1024, 1)
        if sys.platform == "darwin":
            v = _cmd(["sysctl", "-n", "hw.memsize"])
            return round(int(v) / 1024 ** 3, 1) if v else None
        if os.name == "nt":
            import ctypes
            class M(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong), ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                            ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong), ("ullTotalVirtual", ctypes.c_ulonglong),
                            ("ullAvailVirtual", ctypes.c_ulonglong), ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
            m = M(); m.dwLength = ctypes.sizeof(M)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
            return round(m.ullTotalPhys / 1024 ** 3, 1)
    except Exception:
        return None
    return None


def gpus():
    out = _cmd(["nvidia-smi", "--query-gpu=name,memory.total,driver_version", "--format=csv,noheader,nounits"])
    lista = []
    for l in (out or "").splitlines():
        partes = [p.strip() for p in l.split(",")]
        if len(partes) >= 3:
            try:
                lista.append({"nome": partes[0], "vram_gb": round(float(partes[1]) / 1024, 1), "driver": partes[2]})
            except ValueError:
                pass
    cuda = None
    cab = _cmd(["nvidia-smi"])
    if cab and "CUDA Version:" in cab:
        cuda = cab.split("CUDA Version:")[1].split()[0]
    return lista, cuda


def comfy_get(servidor, caminho, timeout=5):
    with urllib.request.urlopen(servidor.rstrip("/") + caminho, timeout=timeout) as r:
        return json.loads(r.read().decode())


def diagnostico(pasta=".", servidor=SERVIDOR_PADRAO):
    lista, cuda = gpus()
    livre = shutil.disk_usage(os.path.abspath(pasta)).free / 1024 ** 3
    torch = _cmd([sys.executable, "-c", "import torch;print(torch.__version__, torch.cuda.is_available())"], timeout=60)
    try:
        comfy = comfy_get(servidor, "/system_stats")
    except Exception:
        comfy = None
    d = {
        "coletado_em": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "onde": "esta máquina (não é o computador do proprietário, a menos que este comando rode nele)",
        "so": f"{platform.system()} {platform.release()} ({platform.machine()})",
        "cpu": platform.processor() or platform.machine(), "nucleos": os.cpu_count(), "ram_gb": memoria_gb(),
        "gpus": lista, "cuda_driver": cuda, "disco_livre_gb": round(livre, 1), "pasta_analisada": os.path.abspath(pasta),
        "python": platform.python_version(), "torch": torch, "ffmpeg": bool(shutil.which("ffmpeg")),
        "comfyui": {"servidor": servidor, "ativo": bool(comfy), "versao": (comfy or {}).get("system", {}).get("comfyui_version")},
    }
    d["recomendacao"] = recomendar(d)
    return d


def recomendar(d):
    vram = max([g["vram_gb"] for g in d.get("gpus") or []] or [0])
    perfil = next(p for p in PERFIS if vram >= p["vram_min_gb"])
    alertas = []
    if perfil["fluxo_central"] and (d.get("disco_livre_gb") or 0) < ESPACO_MIN_GB:
        alertas.append(f"Espaço livre {d.get('disco_livre_gb')} GB < {ESPACO_MIN_GB} GB recomendados: libere espaço antes de baixar os modelos (~17 GB).")
    if perfil["fluxo_central"] and (d.get("ram_gb") or 0) < 16:
        alertas.append("Menos de 16 GB de RAM: o descarregamento para a memória do sistema pode falhar.")
    if vram and not d.get("cuda_driver"):
        alertas.append("Driver NVIDIA sem versão de CUDA detectada: atualize o driver.")
    return {"perfil": perfil["id"], "vram_gb": vram, "detalhes": perfil, "alertas": alertas,
            "local_possivel": perfil["fluxo_central"] or perfil["id"] == "a14b-720p"}


# ------------------------------------------------------------------ workflow
def workflow(modo, prompt, negativo=NEGATIVO_PADRAO, largura=1280, altura=704, quadros=121, fps=24, passos=20, cfg=5.0,
             semente=None, imagem=None, prefixo="central/wan22", sampler="uni_pc", scheduler="simple", shift=8.0):
    """Workflow de API equivalente ao modelo oficial video_wan2_2_5B_ti2v do ComfyUI."""
    if modo not in ("t2v", "i2v"):
        raise ValueError("modo deve ser t2v ou i2v")
    if largura % 32 or altura % 32:
        raise ValueError("largura e altura precisam ser múltiplos de 32 (exigência do nó Wan22ImageToVideoLatent)")
    if (quadros - 1) % 4:
        raise ValueError("quadros deve ser 4n+1 (ex.: 25, 49, 81, 121)")
    if modo == "i2v" and not imagem:
        raise ValueError("i2v exige --imagem")
    semente = int(semente if semente is not None else int.from_bytes(os.urandom(6), "big"))
    w = {
        "1": {"class_type": "UNETLoader", "inputs": {"unet_name": MODELOS_5B["diffusion_models"], "weight_dtype": "default"}},
        "2": {"class_type": "CLIPLoader", "inputs": {"clip_name": MODELOS_5B["text_encoders"], "type": "wan", "device": "default"}},
        "3": {"class_type": "VAELoader", "inputs": {"vae_name": MODELOS_5B["vae"]}},
        "4": {"class_type": "ModelSamplingSD3", "inputs": {"model": ["1", 0], "shift": shift}},
        "5": {"class_type": "CLIPTextEncode", "inputs": {"text": prompt, "clip": ["2", 0]}},
        "6": {"class_type": "CLIPTextEncode", "inputs": {"text": negativo, "clip": ["2", 0]}},
        "7": {"class_type": "Wan22ImageToVideoLatent", "inputs": {"vae": ["3", 0], "width": largura, "height": altura, "length": quadros, "batch_size": 1}},
        "8": {"class_type": "KSampler", "inputs": {"model": ["4", 0], "seed": semente, "steps": passos, "cfg": cfg, "sampler_name": sampler, "scheduler": scheduler,
                                                    "positive": ["5", 0], "negative": ["6", 0], "latent_image": ["7", 0], "denoise": 1.0}},
        "9": {"class_type": "VAEDecode", "inputs": {"samples": ["8", 0], "vae": ["3", 0]}},
        "11": {"class_type": "CreateVideo", "inputs": {"images": ["9", 0], "fps": float(fps)}},
        "12": {"class_type": "SaveVideo", "inputs": {"video": ["11", 0], "filename_prefix": prefixo, "format": "auto"}},
    }
    if modo == "i2v":
        w["10"] = {"class_type": "LoadImage", "inputs": {"image": imagem}}
        w["7"]["inputs"]["start_image"] = ["10", 0]
    return w, semente


# ------------------------------------------------------------------ cliente HTTP
def exigir_local(servidor, permitir_rede):
    host = urllib.parse.urlparse(servidor).hostname
    if host not in ("127.0.0.1", "localhost", "::1") and not permitir_rede:
        raise SystemExit(f"ERRO: servidor {servidor} não é local. A central só usa ComfyUI em 127.0.0.1 (use --permitir-rede apenas numa rede privada sua).")


def http_json(servidor, caminho, corpo=None, timeout=30):
    dados = None if corpo is None else json.dumps(corpo).encode()
    req = urllib.request.Request(servidor.rstrip("/") + caminho, data=dados, headers={"Content-Type": "application/json"} if dados else {})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode() or "{}")
    except urllib.error.HTTPError as e:
        corpo_erro = e.read().decode(errors="replace")[:2000]
        raise SystemExit(f"ERRO HTTP {e.code} em {caminho}: {corpo_erro}")


def enviar_imagem(servidor, caminho):
    limite = f"----central{uuid.uuid4().hex}"
    nome = os.path.basename(caminho)
    corpo = (f"--{limite}\r\nContent-Disposition: form-data; name=\"image\"; filename=\"{nome}\"\r\nContent-Type: application/octet-stream\r\n\r\n").encode() + \
        open(caminho, "rb").read() + f"\r\n--{limite}\r\nContent-Disposition: form-data; name=\"type\"\r\n\r\ninput\r\n--{limite}--\r\n".encode()
    req = urllib.request.Request(servidor.rstrip("/") + "/upload/image", data=corpo, headers={"Content-Type": f"multipart/form-data; boundary={limite}"})
    with urllib.request.urlopen(req, timeout=120) as r:
        resp = json.loads(r.read().decode())
    return (resp.get("subfolder") + "/" if resp.get("subfolder") else "") + resp["name"]


def saidas(historico):
    """Arquivos gerados (vídeos ou imagens) listados no histórico do ComfyUI, qualquer que seja a chave."""
    arquivos = []
    for no in (historico.get("outputs") or {}).values():
        for lista in no.values():
            if isinstance(lista, list):
                arquivos += [x for x in lista if isinstance(x, dict) and x.get("filename")]
    return arquivos


def gerar(a):
    exigir_local(a.servidor, a.permitir_rede)
    stats = http_json(a.servidor, "/system_stats", timeout=10)
    imagem_remota = enviar_imagem(a.servidor, a.imagem) if a.modo == "i2v" else None
    w, semente = workflow(a.modo, a.prompt, a.negativo, a.largura, a.altura, a.quadros, a.fps, a.passos, a.cfg, a.semente, imagem_remota, a.prefixo)
    prompt_id = str(uuid.uuid4())
    inicio = time.time()
    resp = http_json(a.servidor, "/prompt", {"prompt": w, "client_id": "claude-central", "prompt_id": prompt_id})
    if resp.get("node_errors"):
        raise SystemExit("ERRO: o ComfyUI recusou o workflow: " + json.dumps(resp["node_errors"], ensure_ascii=False)[:2000])
    prompt_id = resp.get("prompt_id", prompt_id)
    os.makedirs(a.saida, exist_ok=True)
    manifesto = {"prompt_id": prompt_id, "modo": a.modo, "prompt": a.prompt, "negativo": a.negativo, "semente": semente,
                 "parametros": {"largura": a.largura, "altura": a.altura, "quadros": a.quadros, "fps": a.fps, "passos": a.passos, "cfg": a.cfg,
                                "sampler": "uni_pc", "scheduler": "simple", "shift": 8.0, "modelos": MODELOS_5B},
                 "imagem_inicial": a.imagem, "workflow": w, "servidor": a.servidor,
                 "comfyui": stats.get("system", {}).get("comfyui_version"), "dispositivos": stats.get("devices"),
                 "enviado_em": dt.datetime.now().astimezone().isoformat(timespec="seconds"), "estado": "enviado", "arquivos": []}
    caminho_manifesto = os.path.join(a.saida, f"{prompt_id}.json")
    gravar(caminho_manifesto, manifesto)
    print(f"enviado: {prompt_id} (semente {semente})")
    if not a.esperar:
        return
    while True:
        hist = http_json(a.servidor, f"/history/{prompt_id}", timeout=30).get(prompt_id)
        if hist:
            st = hist.get("status") or {}
            if st.get("status_str") == "error" or (st.get("completed") is False and st.get("status_str") not in (None, "success")):
                manifesto["estado"] = "erro"
                manifesto["erro"] = [m for m in st.get("messages", []) if m and m[0] == "execution_error"]
                gravar(caminho_manifesto, manifesto)
                raise SystemExit(f"ERRO: geração falhou no ComfyUI (detalhes em {caminho_manifesto})")
            if saidas(hist):
                break
        if time.time() - inicio > a.tempo_max:
            manifesto["estado"] = "tempo_esgotado"
            gravar(caminho_manifesto, manifesto)
            raise SystemExit(f"ERRO: tempo máximo de {a.tempo_max}s esgotado; a geração pode continuar no ComfyUI (prompt_id {prompt_id})")
        time.sleep(a.intervalo)
    for arq in saidas(hist):
        q = urllib.parse.urlencode({"filename": arq["filename"], "subfolder": arq.get("subfolder", ""), "type": arq.get("type", "output")})
        destino = os.path.join(a.saida, f"{prompt_id}-{os.path.basename(arq['filename'])}")
        with urllib.request.urlopen(f"{a.servidor.rstrip('/')}/view?{q}", timeout=300) as r, open(destino, "wb") as f:
            shutil.copyfileobj(r, f)
        manifesto["arquivos"].append({"arquivo": destino, "sha256": hashlib.sha256(open(destino, "rb").read()).hexdigest(), "bytes": os.path.getsize(destino)})
    manifesto["estado"] = "concluido"
    manifesto["segundos"] = round(time.time() - inicio, 1)
    gravar(caminho_manifesto, manifesto)
    for x in manifesto["arquivos"]:
        print(f"arquivo: {x['arquivo']}")
    print(f"manifesto: {caminho_manifesto}")


def gravar(caminho, dados):
    with open(caminho, "w", encoding="utf-8") as f:
        json.dump(dados, f, ensure_ascii=False, indent=1)


def modelos(a):
    exigir_local(a.servidor, a.permitir_rede)
    faltam = []
    for classe, entrada, arquivo in [("UNETLoader", "unet_name", MODELOS_5B["diffusion_models"]), ("CLIPLoader", "clip_name", MODELOS_5B["text_encoders"]), ("VAELoader", "vae_name", MODELOS_5B["vae"])]:
        info = http_json(a.servidor, f"/object_info/{classe}")
        opcoes = info.get(classe, {}).get("input", {}).get("required", {}).get(entrada, [[]])[0]
        if arquivo not in opcoes:
            faltam.append(arquivo)
    if faltam:
        print("faltam modelos no ComfyUI:")
        for f in faltam:
            print(f"  {f} ({TAMANHOS_GB[f]} GB) ← {URLS[f]}")
        sys.exit(2)
    print("modelos do Wan 2.2 TI2V-5B instalados")


def main():
    p = argparse.ArgumentParser(prog="wan", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    s = p.add_subparsers(dest="cmd", required=True)
    x = s.add_parser("diagnostico"); x.add_argument("--json", action="store_true"); x.add_argument("--dir", default="."); x.add_argument("--servidor", default=SERVIDOR_PADRAO)
    s.add_parser("perfis")
    for nome in ("workflow", "gerar"):
        x = s.add_parser(nome); x.add_argument("modo", choices=["t2v", "i2v"]); x.add_argument("--prompt", required=True); x.add_argument("--negativo", default=NEGATIVO_PADRAO)
        x.add_argument("--perfil", choices=[q["id"] for q in PERFIS if q["fluxo_central"]], default="ti2v-5b-720p")
        x.add_argument("--largura", type=int); x.add_argument("--altura", type=int); x.add_argument("--quadros", type=int); x.add_argument("--fps", type=int)
        x.add_argument("--passos", type=int, default=20); x.add_argument("--cfg", type=float, default=5.0); x.add_argument("--semente", type=int)
        x.add_argument("--imagem"); x.add_argument("--prefixo", default="central/wan22")
        if nome == "gerar":
            x.add_argument("--servidor", default=SERVIDOR_PADRAO); x.add_argument("--permitir-rede", action="store_true"); x.add_argument("--saida", default="saidas-video")
            x.add_argument("--esperar", action="store_true"); x.add_argument("--tempo-max", type=int, default=3600); x.add_argument("--intervalo", type=float, default=5)
    for nome in ("status", "modelos"):
        x = s.add_parser(nome); x.add_argument("--servidor", default=SERVIDOR_PADRAO); x.add_argument("--permitir-rede", action="store_true")
    a = p.parse_args()
    if a.cmd == "diagnostico":
        d = diagnostico(a.dir, a.servidor)
        if a.json:
            print(json.dumps(d, ensure_ascii=False, indent=1))
        else:
            r = d["recomendacao"]
            print(f"SO: {d['so']} · CPU: {d['cpu']} ({d['nucleos']} núcleos) · RAM: {d['ram_gb']} GB · disco livre: {d['disco_livre_gb']} GB")
            print("GPU: " + (", ".join(f"{g['nome']} {g['vram_gb']} GB (driver {g['driver']})" for g in d["gpus"]) or "nenhuma GPU NVIDIA detectada") + f" · CUDA: {d['cuda_driver'] or '—'}")
            print(f"PyTorch: {d['torch'] or 'não instalado'} · ffmpeg: {'sim' if d['ffmpeg'] else 'não'} · ComfyUI em {a.servidor}: {'ativo' if d['comfyui']['ativo'] else 'não encontrado'}")
            print(f"Perfil recomendado: {r['perfil']} — {r['detalhes']['nota']} ({r['detalhes']['verificado']})")
            for al in r["alertas"]:
                print(f"ALERTA: {al}")
        return
    if a.cmd == "perfis":
        print(json.dumps(PERFIS, ensure_ascii=False, indent=1))
        return
    if a.cmd in ("workflow", "gerar"):
        perfil = next(q for q in PERFIS if q["id"] == a.perfil)
        a.largura = a.largura or perfil["largura"]; a.altura = a.altura or perfil["altura"]
        a.quadros = a.quadros or perfil["quadros"]; a.fps = a.fps or perfil["fps"]
        try:
            if a.cmd == "workflow":
                w, semente = workflow(a.modo, a.prompt, a.negativo, a.largura, a.altura, a.quadros, a.fps, a.passos, a.cfg, a.semente, a.imagem, a.prefixo)
                print(json.dumps(w, ensure_ascii=False, indent=1))
                return
            gerar(a)
        except ValueError as e:
            raise SystemExit(f"ERRO: {e}")
        return
    if a.cmd == "status":
        exigir_local(a.servidor, a.permitir_rede)
        st = http_json(a.servidor, "/system_stats", timeout=10)
        fila = http_json(a.servidor, "/queue", timeout=10)
        print(json.dumps({"comfyui": st.get("system", {}).get("comfyui_version"), "dispositivos": st.get("devices"),
                          "fila_executando": len(fila.get("queue_running", [])), "fila_pendente": len(fila.get("queue_pending", []))}, ensure_ascii=False, indent=1))
        return
    if a.cmd == "modelos":
        modelos(a)


if __name__ == "__main__":
    main()
