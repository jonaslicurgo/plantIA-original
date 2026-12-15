#!/usr/bin/env python3
"""Edição automatizada com ffmpeg (gratuito, local). Biblioteca padrão apenas.

Comandos:
  formatar ENTRADA SAIDA --formato 9x16|1x1|16x9|4x5 [--modo cortar|faixas]   reenquadra para a rede social
  juntar SAIDA CLIPE... [--transicao 0.5] [--formato 9x16]                    concatena com transição suave (xfade)
  legendar ENTRADA SRT SAIDA [--tamanho 16]                                  queima legendas (SRT) no vídeo
  audio ENTRADA SAIDA [--narracao N.wav] [--musica M.mp3] [--volume-musica 0.25] [--sem-ducking]
                                                                           mistura narração e música (a música abaixa sob a voz)
  imagem IMAGEM SAIDA [--segundos 6] [--formato 9x16] [--zoom 1.15]           movimento de câmera em foto (Ken Burns) — alternativa sem GPU
  cartela SAIDA --texto TXT [--segundos 3] [--formato 9x16] [--cor 0x101418]  quadro de texto (abertura/chamada final)

Saída sempre H.264 + AAC, yuv420p, +faststart (aceito por Instagram, Facebook, TikTok e YouTube).
"""
import argparse, json, os, shutil, subprocess, sys, tempfile

FORMATOS = {"9x16": (1080, 1920), "1x1": (1080, 1080), "16x9": (1920, 1080), "4x5": (1080, 1350)}
SAIDA_PADRAO = ["-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart"]


def ffmpeg(args):
    if not shutil.which("ffmpeg"):
        raise SystemExit("ERRO: ffmpeg não encontrado. Windows: winget install Gyan.FFmpeg · Linux: apt install ffmpeg · macOS: brew install ffmpeg")
    r = subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y"] + args, capture_output=True, text=True)
    if r.returncode:
        raise SystemExit("ERRO ffmpeg: " + r.stderr.strip()[-1500:])


def sonda(caminho):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration:stream=codec_type,width,height", "-of", "json", caminho], capture_output=True, text=True)
    if r.returncode:
        raise SystemExit(f"ERRO: não consegui ler {caminho}: {r.stderr.strip()}")
    d = json.loads(r.stdout)
    v = next((s for s in d.get("streams", []) if s.get("codec_type") == "video"), {})
    return {"duracao": float(d.get("format", {}).get("duration", 0) or 0), "largura": v.get("width"), "altura": v.get("height"),
            "tem_audio": any(s.get("codec_type") == "audio" for s in d.get("streams", []))}


def filtro_formato(formato, modo="cortar"):
    w, h = FORMATOS[formato]
    if modo == "faixas":
        return f"scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2:color=black,setsar=1"
    return f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},setsar=1"


def formatar(a):
    ffmpeg(["-i", a.entrada, "-vf", filtro_formato(a.formato, a.modo) + ",fps=30"] + SAIDA_PADRAO + [a.saida])


def juntar(a):
    clipes = a.clipes
    if len(clipes) < 2:
        raise SystemExit("ERRO: informe ao menos 2 clipes")
    infos = [sonda(c) for c in clipes]
    entradas, filtros = [], []
    for i, (c, info) in enumerate(zip(clipes, infos)):
        entradas += ["-i", c]
        filtros.append(f"[{i}:v]{filtro_formato(a.formato)},fps=30,format=yuv420p[v{i}]")
        if info["tem_audio"]:
            filtros.append(f"[{i}:a]aformat=sample_rates=48000:channel_layouts=stereo[a{i}]")
        else:
            filtros.append(f"anullsrc=r=48000:cl=stereo,atrim=0:{info['duracao']}[a{i}]")
    t = a.transicao
    acum, ultimo_v, ultimo_a = infos[0]["duracao"], "v0", "a0"
    for i in range(1, len(clipes)):
        off = max(acum - t, 0)
        filtros.append(f"[{ultimo_v}][v{i}]xfade=transition=fade:duration={t}:offset={off:.3f}[vx{i}]")
        filtros.append(f"[{ultimo_a}][a{i}]acrossfade=d={t}[ax{i}]")
        ultimo_v, ultimo_a = f"vx{i}", f"ax{i}"
        acum = acum + infos[i]["duracao"] - t
    ffmpeg(entradas + ["-filter_complex", ";".join(filtros), "-map", f"[{ultimo_v}]", "-map", f"[{ultimo_a}]"] + SAIDA_PADRAO + [a.saida])


def legendar(a):
    srt = os.path.abspath(a.srt).replace("\\", "/").replace(":", "\\:").replace("'", "\\'")
    estilo = f"FontName=DejaVu Sans,FontSize={a.tamanho},PrimaryColour=&H00FFFFFF,OutlineColour=&H00000000,BorderStyle=1,Outline=2,Shadow=0,MarginV=60,Alignment=2"
    ffmpeg(["-i", a.entrada, "-vf", f"subtitles='{srt}':force_style='{estilo}'"] + SAIDA_PADRAO + [a.saida])


def audio(a):
    if not a.narracao and not a.musica:
        raise SystemExit("ERRO: informe --narracao e/ou --musica")
    info = sonda(a.entrada)
    entradas, filtros, idx = ["-i", a.entrada], [], 1
    if a.narracao:
        entradas += ["-i", a.narracao]; filtros.append(f"[{idx}:a]aformat=channel_layouts=stereo,volume=1.0[voz]"); idx += 1
    if a.musica:
        entradas += ["-stream_loop", "-1", "-i", a.musica]
        filtros.append(f"[{idx}:a]aformat=channel_layouts=stereo,volume={a.volume_musica},atrim=0:{info['duracao']},afade=t=out:st={max(info['duracao'] - 1.5, 0):.2f}:d=1.5[mus]")
    if a.narracao and a.musica:
        if a.sem_ducking:
            filtros.append("[voz][mus]amix=inputs=2:duration=first:normalize=0[mix]")
        else:
            filtros.append("[voz]asplit=2[voz1][voz2];[mus][voz1]sidechaincompress=threshold=0.03:ratio=8:attack=20:release=400[musd];[voz2][musd]amix=inputs=2:duration=longest:normalize=0[mix]")
        final = "[mix]"
    else:
        final = "[voz]" if a.narracao else "[mus]"
    filtros.append(f"{final}loudnorm=I=-14:TP=-1.5:LRA=11[aout]")  # -14 LUFS: referência usual das redes
    ffmpeg(entradas + ["-filter_complex", ";".join(filtros), "-map", "0:v", "-map", "[aout]", "-c:v", "copy", "-c:a", "aac", "-b:a", "160k", "-shortest", "-movflags", "+faststart", a.saida])


def imagem(a):
    w, h = FORMATOS[a.formato]
    quadros = int(a.segundos * 30)
    z = a.zoom
    vf = (f"scale={w*2}:{h*2}:force_original_aspect_ratio=increase,crop={w*2}:{h*2},"
          f"zoompan=z='1+({z}-1)*on/{quadros}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={quadros}:s={w}x{h}:fps=30,setsar=1,format=yuv420p")
    ffmpeg(["-loop", "1", "-i", a.imagem, "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo", "-vf", vf, "-t", str(a.segundos), "-shortest"] + SAIDA_PADRAO + [a.saida])


def cartela(a):
    w, h = FORMATOS[a.formato]
    with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8") as f:
        f.write(a.texto)
        txt = f.name
    try:
        caminho = txt.replace("\\", "/").replace(":", "\\:")
        vf = f"drawtext=textfile='{caminho}':fontcolor=white:fontsize={int(w/14)}:x=(w-text_w)/2:y=(h-text_h)/2:line_spacing=12"
        ffmpeg(["-f", "lavfi", "-i", f"color=c={a.cor}:s={w}x{h}:d={a.segundos}:r=30", "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo",
                "-vf", vf, "-t", str(a.segundos), "-shortest"] + SAIDA_PADRAO + [a.saida])
    finally:
        os.unlink(txt)


def main():
    p = argparse.ArgumentParser(prog="editar", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    s = p.add_subparsers(dest="cmd", required=True)
    x = s.add_parser("formatar"); x.add_argument("entrada"); x.add_argument("saida"); x.add_argument("--formato", choices=FORMATOS, default="9x16"); x.add_argument("--modo", choices=["cortar", "faixas"], default="cortar"); x.set_defaults(f=formatar)
    x = s.add_parser("juntar"); x.add_argument("saida"); x.add_argument("clipes", nargs="+"); x.add_argument("--transicao", type=float, default=0.5); x.add_argument("--formato", choices=FORMATOS, default="9x16"); x.set_defaults(f=juntar)
    x = s.add_parser("legendar"); x.add_argument("entrada"); x.add_argument("srt"); x.add_argument("saida"); x.add_argument("--tamanho", type=int, default=16); x.set_defaults(f=legendar)
    x = s.add_parser("audio"); x.add_argument("entrada"); x.add_argument("saida"); x.add_argument("--narracao"); x.add_argument("--musica"); x.add_argument("--volume-musica", type=float, default=0.25); x.add_argument("--sem-ducking", action="store_true"); x.set_defaults(f=audio)
    x = s.add_parser("imagem"); x.add_argument("imagem"); x.add_argument("saida"); x.add_argument("--segundos", type=float, default=6); x.add_argument("--formato", choices=FORMATOS, default="9x16"); x.add_argument("--zoom", type=float, default=1.15); x.set_defaults(f=imagem)
    x = s.add_parser("cartela"); x.add_argument("saida"); x.add_argument("--texto", required=True); x.add_argument("--segundos", type=float, default=3); x.add_argument("--formato", choices=FORMATOS, default="9x16"); x.add_argument("--cor", default="0x101418"); x.set_defaults(f=cartela)
    a = p.parse_args()
    a.f(a)
    print(f"ok: {a.saida}")


if __name__ == "__main__":
    main()
