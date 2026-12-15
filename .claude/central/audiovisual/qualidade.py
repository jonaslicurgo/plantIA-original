#!/usr/bin/env python3
"""Auditoria técnica de vídeo antes da entrega (ffprobe/ffmpeg, local). Biblioteca padrão apenas.

  qualidade.py VIDEO [--destino reels|tiktok|shorts|feed|youtube] [--json]

Verifica: resolução e proporção do destino, duração, fps, codecs (H.264/AAC), áudio presente, volume integrado (LUFS),
picos, trechos pretos, quadros congelados e silêncio. Sai com código 0 (aprovado), 1 (reprovado) ou 2 (erro de leitura).
A revisão humana de conteúdo (marca, texto, alegações, direitos) continua obrigatória: este script só mede o técnico.
"""
import argparse, json, re, shutil, subprocess, sys

DESTINOS = {  # limites conferidos nas páginas de ajuda das plataformas; ajuste se mudarem
    "reels":   {"proporcao": (9, 16), "min_lado": 1080, "dur_max": 180, "dur_min": 3},
    "tiktok":  {"proporcao": (9, 16), "min_lado": 720, "dur_max": 600, "dur_min": 3},
    "shorts":  {"proporcao": (9, 16), "min_lado": 1080, "dur_max": 180, "dur_min": 3},
    "feed":    {"proporcao": (4, 5), "min_lado": 1080, "dur_max": 600, "dur_min": 3, "aceita": [(1, 1), (4, 5), (16, 9)]},
    "youtube": {"proporcao": (16, 9), "min_lado": 1080, "dur_max": None, "dur_min": 1},
}


def rodar(args):
    return subprocess.run(args, capture_output=True, text=True)


def medir(video):
    r = rodar(["ffprobe", "-v", "error", "-show_entries", "format=duration,bit_rate:stream=codec_type,codec_name,width,height,r_frame_rate,pix_fmt", "-of", "json", video])
    if r.returncode:
        raise RuntimeError(r.stderr.strip() or "ffprobe falhou")
    d = json.loads(r.stdout)
    v = next((s for s in d["streams"] if s["codec_type"] == "video"), None)
    a = next((s for s in d["streams"] if s["codec_type"] == "audio"), None)
    num, den = (v or {}).get("r_frame_rate", "0/1").split("/")
    m = {"duracao": round(float(d["format"].get("duration", 0)), 2), "largura": (v or {}).get("width"), "altura": (v or {}).get("height"),
         "fps": round(float(num) / float(den or 1), 2) if v else 0, "codec_video": (v or {}).get("codec_name"), "pix_fmt": (v or {}).get("pix_fmt"),
         "codec_audio": (a or {}).get("codec_name"), "tem_audio": bool(a)}
    filtros = "blackdetect=d=0.5:pix_th=0.10,freezedetect=n=0.003:d=1.5"
    r = rodar(["ffmpeg", "-hide_banner", "-nostats", "-i", video, "-vf", filtros] + (["-af", "ebur128=peak=true,silencedetect=n=-45dB:d=1.5"] if a else []) + ["-f", "null", "-"])
    log = r.stderr
    m["trechos_pretos"] = [{"inicio": float(x), "fim": float(y)} for x, y in re.findall(r"black_start:([\d.]+) black_end:([\d.]+)", log)]
    m["congelamentos"] = [float(x) for x in re.findall(r"freeze_start: ([\d.]+)", log)]
    m["silencios"] = [float(x) for x in re.findall(r"silence_start: ([\-\d.]+)", log)]
    lufs = re.findall(r"I:\s+(-?[\d.]+) LUFS", log)
    pico = re.findall(r"Peak:\s+(-?[\d.]+) dBFS", log)
    m["lufs_integrado"] = float(lufs[-1]) if lufs else None
    m["pico_dbfs"] = float(pico[-1]) if pico else None
    return m


def avaliar(m, destino):
    reg = DESTINOS[destino]
    falhas, alertas = [], []
    w, h = m["largura"] or 0, m["altura"] or 0
    aceitas = reg.get("aceita", [reg["proporcao"]])
    if not any(abs(w * ph - h * pw) <= max(w, h) * 0.01 * max(pw, ph) for pw, ph in aceitas):
        falhas.append(f"proporção {w}x{h} não é {' ou '.join(f'{a}:{b}' for a, b in aceitas)} ({destino})")
    if min(w, h) < reg["min_lado"]:
        falhas.append(f"resolução baixa: lado menor {min(w, h)} < {reg['min_lado']}")
    if reg["dur_max"] and m["duracao"] > reg["dur_max"]:
        falhas.append(f"duração {m['duracao']}s acima de {reg['dur_max']}s")
    if m["duracao"] < reg["dur_min"]:
        falhas.append(f"duração {m['duracao']}s abaixo de {reg['dur_min']}s")
    if m["codec_video"] != "h264":
        alertas.append(f"codec de vídeo {m['codec_video']} (H.264 é o mais compatível)")
    if m["pix_fmt"] not in ("yuv420p", None):
        alertas.append(f"pix_fmt {m['pix_fmt']} (use yuv420p)")
    if not (23 <= m["fps"] <= 60):
        alertas.append(f"fps {m['fps']} fora de 24–60")
    if not m["tem_audio"]:
        alertas.append("sem faixa de áudio (redes tocam sem som, mas legendas viram obrigatórias)")
    elif m["codec_audio"] != "aac":
        alertas.append(f"codec de áudio {m['codec_audio']} (use AAC)")
    if m["lufs_integrado"] is not None and m["lufs_integrado"] > -60 and not (-18 <= m["lufs_integrado"] <= -11):
        alertas.append(f"volume {m['lufs_integrado']} LUFS fora de -18…-11 (referência -14)")
    if m["pico_dbfs"] is not None and m["pico_dbfs"] > -0.5:
        alertas.append(f"pico {m['pico_dbfs']} dBFS: risco de distorção")
    for t in m["trechos_pretos"]:
        (falhas if (t["fim"] - t["inicio"]) > 1.0 and t["inicio"] > 0.2 else alertas).append(f"tela preta {t['inicio']}s–{t['fim']}s")
    for c in m["congelamentos"]:
        alertas.append(f"imagem parada a partir de {c}s (verifique se é intencional)")
    if m["tem_audio"] and m["silencios"]:
        alertas.append(f"silêncio a partir de {', '.join(str(s) for s in m['silencios'][:5])}s")
    return {"aprovado": not falhas, "falhas": falhas, "alertas": alertas}


def main():
    p = argparse.ArgumentParser(prog="qualidade", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("video"); p.add_argument("--destino", choices=DESTINOS, default="reels"); p.add_argument("--json", action="store_true")
    a = p.parse_args()
    if not shutil.which("ffprobe"):
        print("ERRO: ffprobe não encontrado (vem com o ffmpeg)"); sys.exit(2)
    try:
        m = medir(a.video)
    except Exception as e:
        print(f"ERRO: não consegui analisar {a.video}: {e}"); sys.exit(2)
    r = avaliar(m, a.destino)
    if a.json:
        print(json.dumps({"video": a.video, "destino": a.destino, "medidas": m, **r}, ensure_ascii=False, indent=1))
    else:
        print(f"{a.video} → {a.destino}: {m['largura']}x{m['altura']} · {m['duracao']}s · {m['fps']} fps · {m['codec_video']}/{m['codec_audio']} · {m['lufs_integrado']} LUFS")
        for f in r["falhas"]:
            print(f"REPROVA: {f}")
        for al in r["alertas"]:
            print(f"ALERTA: {al}")
        print("APROVADO (técnico)" if r["aprovado"] else "REPROVADO")
    sys.exit(0 if r["aprovado"] else 1)


if __name__ == "__main__":
    main()
