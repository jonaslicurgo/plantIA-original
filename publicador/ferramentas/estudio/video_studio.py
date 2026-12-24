#!/usr/bin/env python3
"""PLANET-IA Video Studio — Reels premium sem placa de vídeo dedicada.

    python3 video_studio.py auditar
    python3 video_studio.py reel 09-reel-calendula SAIDA --repo R --telas T --fontes F [--trilha ID] [--sem-narracao]
    python3 video_studio.py verificar VIDEO.mp4

Etapas de `reel`: roteiro (reels/<id>.json) → narração pt-BR (Piper, local) → legendas queimadas palavra a palavra →
quadros animados no navegador (30 qps) → trilha registrada (trilhas.py), ajustada ao andamento do Reel e com o início
num tempo da música → efeitos nos tempos da música → música abaixa sob a voz → −14 LUFS → MP4 H.264/AAC 1080×1920 →
verificação automática → prévia obrigatória (previa.html e capa), com "aprovada": false.

O estúdio NUNCA publica, agenda nem copia para a fila. Publicar exige a aprovação expressa do proprietário,
registrada por ele em aprovacao.json na pasta da peça (ver pode_publicar()).
"""
import argparse, importlib.util, json, shutil, subprocess, sys, wave
from datetime import datetime
from html import escape
from pathlib import Path
import numpy as np

AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI))
import movimento as MV  # noqa: E402
import narracao as NR  # noqa: E402
import trilhas as TR  # noqa: E402

SR = 48000
CENTRAL_QC = None


def _qualidade():
    """Reaproveita o verificador da central (.claude/central/audiovisual/qualidade.py) quando existir."""
    global CENTRAL_QC
    if CENTRAL_QC is None:
        import os
        extra = [Path(os.environ["PLANETIA_CENTRAL"])] if os.environ.get("PLANETIA_CENTRAL") else []
        for base in [*extra, AQUI, *AQUI.parents, Path.cwd(), *Path.cwd().parents]:
            c = base / ".claude/central/audiovisual/qualidade.py"
            if c.exists():
                spec = importlib.util.spec_from_file_location("qualidade", c); CENTRAL_QC = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(CENTRAL_QC); break
        else:
            CENTRAL_QC = False
    return CENTRAL_QC


def auditar():
    def tem(cmd):
        return shutil.which(cmd) is not None
    def mod(m):
        return importlib.util.find_spec(m) is not None
    ff = subprocess.run(["ffmpeg", "-hide_banner", "-buildconf"], capture_output=True, text=True).stdout if tem("ffmpeg") else ""
    itens = [
        ("ffmpeg (edição, mixagem, exportação)", tem("ffmpeg"), "apt install ffmpeg"),
        ("ffmpeg com libx264", "libx264" in ff, "ffmpeg completo da distribuição"),
        ("ffmpeg com rubberband (ajuste de andamento)", "librubberband" in ff, "opcional: usa atempo se faltar"),
        ("Node + Playwright (quadros animados)", tem("node") and subprocess.run(["node", "-e", "require('playwright')"], capture_output=True).returncode == 0, "npm i playwright"),
        ("numpy", mod("numpy"), "pip install numpy"), ("mido (partituras)", mod("mido"), "pip install mido"),
        ("Pillow", mod("PIL"), "pip install pillow"),
        ("FluidSynth + FluidR3_GM (trilhas originais)", tem("fluidsynth") and Path("/usr/share/sounds/sf2/FluidR3_GM.sf2").exists(), "apt install fluidsynth fluid-soundfont-gm"),
        ("Piper (narração local)", mod("piper"), "pip install piper-tts"),
        ("voz pt-BR com licença comercial em vozes/", NR.voz_padrao() is not None, "ver SKILL.md: instalar voz"),
        ("verificador da central (qualidade.py)", bool(_qualidade()), ".claude/central/audiovisual/qualidade.py"),
    ]
    for nome, ok, como in itens:
        print(f"[{'ok' if ok else '--'}] {nome}" + ("" if ok else f"   → {como}"))
    print("\nTrilhas registradas:"); [print("  ", r["id"], r["bpm"], "BPM ·", r["origem"], "·", ",".join(r["plataformas"])) for r in TR.ler_registro()]
    return all(ok for _, ok, _ in itens[:8])


# ---------------- áudio ----------------
def ler(p, canais=2):
    return TR.para_wav(p, SR, canais)


def trilha_no_andamento(reg, bpm_reel, dur, inicio_compassos=0):
    """Decodifica a trilha, ajusta o andamento ao do Reel (sem mudar o tom) e começa num tempo da música."""
    bpm = reg["bpm"]; razao = bpm_reel / bpm
    for k in (2, 0.5):
        if not 0.88 <= razao <= 1.12 and 0.88 <= razao * k <= 1.12:
            razao *= k
    if not 0.88 <= razao <= 1.12:
        raise SystemExit(f"a trilha tem {bpm} BPM e o Reel foi montado em {bpm_reel} BPM: diferença grande demais para ajustar sem perda. "
                         "Escolha outra trilha (90–130 BPM) ou um Reel com outro andamento.")
    ini = reg.get("primeira_batida_s", 0.0) + inicio_compassos * 4 * 60 / bpm
    filtro = f"rubberband=tempo={razao:.5f}" if abs(razao - 1) > 0.002 else "anull"
    r = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{ini:.4f}", "-i", str(reg["caminho"]), "-af", filtro,
                        "-ac", "2", "-ar", str(SR), "-f", "s16le", "-"], capture_output=True)
    if r.returncode:  # sem rubberband: atempo
        r = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{ini:.4f}", "-i", str(reg["caminho"]), "-af", f"atempo={razao:.5f}",
                            "-ac", "2", "-ar", str(SR), "-f", "s16le", "-"], capture_output=True, check=True)
    x = np.frombuffer(r.stdout, dtype=np.int16).astype(np.float32).reshape(-1, 2) / 32768
    n = int(SR * dur)
    if len(x) < n:
        raise SystemExit(f"trilha curta demais: {len(x) / SR:.1f} s para um Reel de {dur:.1f} s")
    return x[:n], {"razao_andamento": round(razao, 4), "inicio_na_trilha_s": round(ini, 3)}


def rms(x):
    return float(np.sqrt(np.mean(np.square(x)) + 1e-12))


def mixar(musica, efeitos, voz, legendas, dur, destino):
    n = int(SR * dur)
    mus = musica / rms(musica) * 0.07 if musica is not None else np.zeros((n, 2), np.float32)  # cama musical (None = versão sem música)
    fx = np.zeros((n, 2), np.float32)
    gerar = {"whoosh": MV.whoosh, "obturador": MV.obturador, "toque": MV.toque, "brilho": MV.brilho}
    for t, nome, ganho, *arg in efeitos:
        s = MV.subida(arg[0]) if nome == "subida" else gerar[nome]()
        a = int(SR * t); b = min(n, a + len(s))
        fx[a:b] += (ganho * 0.55 * s[: b - a])[:, None]  # efeitos discretos
    ganho = np.ones(n, np.float32); medidas = {}
    if voz is not None:
        v = np.zeros(n, np.float32); m = min(n, len(voz)); v[:m] = voz[:m]
        ativo = np.zeros(n, bool)
        for l in legendas:
            ativo[int(SR * l["a"]): int(SR * (l["a"] + l["dur"]))] = True
        v *= 0.16 / rms(v[ativo])
        alvo = np.where(ativo, 10 ** (-9 / 20), 1.0).astype(np.float32)  # música −9 dB sob a voz
        sobe, desce = int(SR * 0.12), int(SR * 0.35)
        for i in range(1, n):  # envelope com ataque rápido e retorno suave
            d = alvo[i] - ganho[i - 1]
            ganho[i] = ganho[i - 1] + d / (sobe if d < 0 else desce)
        mus *= ganho[:, None]
        if musica is not None:
            medidas["voz_sobre_musica_db"] = round(float(20 * np.log10(rms(v[ativo]) / rms(mus[ativo].mean(axis=1)))), 1)
        mix = mus + fx + v[:, None]
    else:
        mix = mus + fx
    f = int(SR * 0.8); mix[-f:] *= np.linspace(1, 0, f)[:, None]
    bruto = destino.with_suffix(".bruto.wav")
    with wave.open(str(bruto), "wb") as w:
        w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR); w.writeframes((np.clip(mix, -1, 1) * 32767).astype(np.int16).tobytes())
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(bruto), "-af", "loudnorm=I=-14:TP=-2:LRA=9,alimiter=limit=0.75:attack=2:release=60:level=false", "-ar", str(SR), str(destino)], check=True)
    bruto.unlink()
    return medidas


# ---------------- verificação ----------------
def verificar(video, esperado=None, bpm=None, efeitos=None):
    q = _qualidade(); rel = {"falhas": [], "alertas": []}
    if q:
        m = q.medir(str(video)); r = q.avaliar(m, "reels")
        rel.update(medidas=m, falhas=list(r["falhas"]), alertas=list(r["alertas"]))
    else:
        rel["alertas"].append("verificador da central ausente: só verificações básicas")
        m = {}
    p = json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,width,height", "-of", "json", str(video)],
                                  capture_output=True, text=True).stdout)
    v = [s for s in p["streams"] if s["codec_type"] == "video"][0]
    if (v["width"], v["height"]) != (1080, 1920):
        rel["falhas"].append(f"resolução {v['width']}x{v['height']} (exigido 1080x1920)")
    if not any(s["codec_type"] == "audio" for s in p["streams"]):
        rel["falhas"].append("sem áudio")
    if esperado and m and abs(m["duracao"] - esperado) > 0.15:
        rel["falhas"].append(f"duração {m['duracao']} s diferente da planejada {esperado} s")
    if m and m.get("lufs_integrado") is not None and not (-15.5 <= m["lufs_integrado"] <= -12.5):
        rel["falhas"].append(f"volume {m['lufs_integrado']} LUFS fora de −14 ± 1,5")
    if m and m.get("pico_dbfs") is not None and m["pico_dbfs"] > -1.0:
        rel["falhas"].append(f"pico {m['pico_dbfs']} dBFS acima de −1")
    if m and m.get("silencios"):
        rel["falhas"].append(f"silêncio em {m['silencios'][:3]}")
    if bpm and efeitos:
        T = 60 / bpm
        fora = [round(t, 3) for t, *_ in efeitos if min(t % T, T - t % T) > 0.02 and t > 0.2]
        rel["sincronia"] = "todos os cortes e efeitos no tempo da música" if not fora else f"fora do tempo: {fora}"
        if fora:
            rel["alertas"].append(f"efeitos fora da grade de {bpm} BPM: {fora}")
    rel["aprovado_tecnico"] = not rel["falhas"]
    return rel


# ---------------- prévia e trava de publicação ----------------
def pode_publicar(pasta):
    """Só devolve True com aprovacao.json assinado pelo proprietário para exatamente este arquivo de vídeo."""
    a = Path(pasta) / "aprovacao.json"
    if not a.exists():
        return False
    d = json.loads(a.read_text())
    return d.get("aprovado_por") == "proprietario" and d.get("sha256_video") == TR.sha256(Path(pasta) / "reel.mp4")


def previa(d, meta):
    falas = "".join(f"<li><b>{l['a']:.1f}s</b> {escape(l['txt'])}</li>" for l in meta.get("legendas", []))
    qc = meta["verificacao"]
    tr = meta["trilha"]
    h = f"""<!doctype html><html lang=pt-BR><meta charset=utf-8><title>Prévia — {escape(meta['id'])}</title>
<style>body{{font:16px system-ui;margin:24px;background:#f4f1ec;color:#1b1b1b}}main{{display:flex;gap:32px;flex-wrap:wrap}}
video{{height:80vh;border-radius:14px;background:#000}}section{{max-width:560px}}.selo{{display:inline-block;padding:6px 12px;border-radius:8px;
background:#b3261e;color:#fff;font-weight:700}}.ok{{color:#1e6b34}}.f{{color:#b3261e}}code{{background:#e8e2d8;padding:1px 5px;border-radius:4px}}</style>
<h1>{escape(meta['id'])} <span class=selo>PRÉVIA — NÃO PUBLICAR SEM APROVAÇÃO</span></h1><main>
<video src="reel.mp4" controls playsinline poster="capa.jpg"></video><section>
<h2>Trilha</h2><p><b>{escape(tr['titulo'])}</b> — {escape(tr['autor'])}<br>Origem: {escape(tr['origem_descricao'])}<br>Licença: {escape(tr['licenca'])}<br>
Comprovante: {escape(tr['comprovante'])}<br>Plataformas cobertas: {escape(', '.join(tr['plataformas']))}<br>Andamento: {tr['bpm']} BPM (ajuste ×{meta['audio']['razao_andamento']})</p>
<h2>Narração e legendas</h2><p>{escape(str(meta['narracao'].get('narracao')))} · voz {escape(str(meta['narracao'].get('voz', '—')))}</p><ol>{falas}</ol>
<h2>Verificação automática</h2><p class={'ok' if qc['aprovado_tecnico'] else 'f'}><b>{'aprovada no técnico' if qc['aprovado_tecnico'] else 'REPROVADA no técnico'}</b>
 · {qc.get('medidas', {}).get('duracao', '?')} s · {qc.get('medidas', {}).get('lufs_integrado', '?')} LUFS · {escape(qc.get('sincronia', ''))}</p>
<ul>{''.join(f'<li class=f>{escape(x)}</li>' for x in qc['falhas'])}{''.join(f'<li>{escape(x)}</li>' for x in qc['alertas'])}</ul>
<h2>Fotos</h2><ul>{''.join(f"<li>{escape(f['autor'])} · {escape(f['licenca'])} · {escape(f['fonte'])}</li>" for f in meta['fotos'])}</ul>
<p>Aprovação: somente o proprietário, criando <code>aprovacao.json</code> nesta pasta. A verificação automática não substitui a revisão humana.</p>
</section></main></html>"""
    (d / "previa.html").write_text(h)


# ---------------- Reel completo ----------------
def reel(rid, out, repo, telas, fontes, trilha=None, narrar=True, plataforma="instagram"):
    roteiro = json.loads((AQUI / "reels" / f"{rid}.json").read_text())
    d, corpo, js, fx, dur, pl = MV.preparar(rid, out, repo, telas, fontes)
    reg = TR.obter(trilha or roteiro.get("trilha") or pl["trilha"], plataforma)
    voz, legendas, info_voz = (None, [], {"narracao": "desligada (--sem-narracao)"})
    if narrar:
        voz, legendas, info_voz = NR.narrar(roteiro["falas"], d / "falas", roteiro.get("velocidade", 1.0))
    extra = NR.camada_legendas(legendas) if legendas else None
    q = MV.quadros(d, corpo, js, dur, pl, extra)
    musica, ajuste = trilha_no_andamento(reg, pl["bpm"], dur, roteiro.get("inicio_compassos", 0))
    medidas = mixar(musica, fx, voz, legendas, dur, d / "audio.wav")
    MV.exportar(q, d / "audio.wav", d / "reel.mp4")
    if legendas:
        NR.srt(legendas, d / "legendas.srt")
    from PIL import Image
    Image.open(q / f"q{round(pl['capa_s'] * MV.FPS):04d}.jpg").convert("RGB").save(d / "capa.jpg", quality=93)
    qc = verificar(d / "reel.mp4", dur, pl["bpm"], fx)
    meta = json.loads((d / "peca.json").read_text()) if (d / "peca.json").exists() else {}
    meta.pop("roteiro", None); meta.pop("creditos", None)
    meta.update({"roteiro": [{"t": f["t"], "fala": f["texto"]} for f in roteiro["falas"]] if narrar else [], "id": rid, "aprovada": False, "publicacao": "bloqueada até aprovação expressa do proprietário",
                 "gerado_em": datetime.now().isoformat(timespec="seconds"), "duracao_s": dur, "formato": "1080x1920 H.264/AAC 30 qps",
                 "trilha": {k: v for k, v in reg.items() if k != "caminho"}, "audio": {**ajuste, **medidas, "loudness_alvo": "−14 LUFS, pico ≤ −2 dBFS"},
                 "narracao": info_voz, "legendas": legendas, "fotos": pl["fotos_usadas"], "verificacao": qc,
                 "fontes": "SIL Open Font License 1.1 (@fontsource)", "efeitos": "sintetizados pelo estúdio (originais)"})
    (d / "peca.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1, default=str))
    previa(d, meta)
    shutil.rmtree(d / "falas", ignore_errors=True)
    print(f"{rid}: {dur} s · trilha {reg['id']} · {'narração ' + str(len(legendas)) + ' falas' if legendas else 'sem narração'} · "
          f"técnico {'OK' if qc['aprovado_tecnico'] else 'REPROVADO'} · {qc.get('sincronia', '')} · {medidas}")
    for x in qc["falhas"] + qc["alertas"]:
        print("   -", x)
    return qc["aprovado_tecnico"]


def comparar(pasta, saida):
    """Duas versões do mesmo Reel já gerado: COM e SEM música. O vídeo é copiado sem recompressão (imagem idêntica);
    narração (uma única síntese), efeitos e legendas iguais; só a trilha muda."""
    meta = json.loads((pasta / "peca.json").read_text()); rid = meta["id"]
    roteiro = json.loads((AQUI / "reels" / f"{rid}.json").read_text()); pl = MV.PLANOS[rid]; dur = meta["duracao_s"]
    _, _, fx, _ = MV.PLANOS[rid]["fn"]({"foto": {"arquivo": "", "autor": "", "licenca": ""}, "tela": "", "tela_cred": "",
        "fa": {"arquivo": "", "autor": "", "licenca": ""}, "fb": {"arquivo": "", "autor": "", "licenca": ""}, "ta": "", "tb": "",
        "ta_cred": "", "tb_cred": ""}, {"realce": [392, 262]})
    voz, legendas, info = NR.narrar(roteiro["falas"], saida / "_falas", roteiro.get("velocidade", 1.0))
    for l_novo, l_video in zip(legendas, meta["legendas"]):  # as legendas já estão gravadas na imagem: a fala tem de coincidir
        if abs(l_novo["a"] - l_video["a"]) > 0.001 or abs(l_novo["dur"] - l_video["dur"]) > 0.08:
            raise SystemExit(f"a narração ressintetizada não coincide com a legenda gravada ('{l_video['txt']}'): gere o Reel de novo")
    reg = TR.obter(meta["trilha"]["id"]); musica, _ = trilha_no_andamento(reg, pl["bpm"], dur, roteiro.get("inicio_compassos", 0))
    saida.mkdir(parents=True, exist_ok=True); out = {}
    for nome, mus in (("com-musica", musica), ("sem-musica", None)):
        a = saida / f"_{nome}.wav"; mixar(mus, fx, voz, legendas, dur, a)
        v = saida / f"{rid}-{nome}.mp4"
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(pasta / "reel.mp4"), "-i", str(a), "-map", "0:v", "-map", "1:a",
                        "-c:v", "copy", "-c:a", "aac", "-b:a", "256k", "-ar", "48000", "-shortest", "-movflags", "+faststart", str(v)], check=True)
        a.unlink(); out[nome] = verificar(v, dur, pl["bpm"], fx)
        print(nome, "técnico", "OK" if out[nome]["aprovado_tecnico"] else "REPROVADO", out[nome].get("medidas", {}).get("lufs_integrado"), "LUFS", out[nome]["falhas"] + out[nome]["alertas"])
    shutil.rmtree(saida / "_falas", ignore_errors=True)
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    s = ap.add_subparsers(dest="cmd", required=True)
    s.add_parser("auditar")
    x = s.add_parser("comparar"); x.add_argument("pasta", type=Path); x.add_argument("saida", type=Path)
    x = s.add_parser("verificar"); x.add_argument("video")
    x = s.add_parser("reel"); x.add_argument("ids", nargs="+"); x.add_argument("--saida", type=Path, required=True)
    x.add_argument("--repo", type=Path, required=True); x.add_argument("--telas", type=Path, required=True)
    x.add_argument("--fontes", type=Path, required=True); x.add_argument("--trilha"); x.add_argument("--sem-narracao", action="store_true")
    x.add_argument("--plataforma", default="instagram", choices=["instagram", "facebook", "tiktok", "youtube"])
    a = ap.parse_args()
    if a.cmd == "comparar":
        r = comparar(a.pasta, a.saida); sys.exit(0 if all(x["aprovado_tecnico"] for x in r.values()) else 1)
    if a.cmd == "auditar":
        sys.exit(0 if auditar() else 1)
    if a.cmd == "verificar":
        r = verificar(Path(a.video)); print(json.dumps({k: v for k, v in r.items() if k != "medidas"}, ensure_ascii=False, indent=1))
        sys.exit(0 if r["aprovado_tecnico"] else 1)
    ok = all([reel(i, a.saida, a.repo, a.telas, a.fontes, a.trilha, not a.sem_narracao, a.plataforma) for i in a.ids])
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
