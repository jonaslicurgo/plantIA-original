#!/usr/bin/env python3
"""Narração em português do Brasil e legendas sincronizadas (PLANET-IA Video Studio).

Voz: Piper (síntese neural local, gratuita, roda em CPU; programa GPL-3.0). O modelo de voz fica em vozes/
(o git ignora os arquivos .onnx). Cada fala é sintetizada separadamente, então o início e o fim de cada legenda
são exatos; dentro da fala, o tempo de cada palavra é estimado pelo número de letras (destaque palavra a palavra).

    python3 narracao.py vozes                      # lista vozes instaladas e a licença registrada de cada uma
    python3 narracao.py testar "Texto" saida.wav   # sintetiza uma frase para ouvir
"""
import json, re, subprocess, sys, wave
from pathlib import Path
import numpy as np

AQUI = Path(__file__).resolve().parent
VOZES = AQUI / "vozes"
SR = 48000


def vozes():
    out = []
    for m in sorted(VOZES.glob("*.onnx")):
        lic = m.with_suffix(".licenca.json")
        out.append({"modelo": m, "licenca": json.loads(lic.read_text()) if lic.exists() else None})
    return out


def voz_padrao():
    vs = [v for v in vozes() if v["licenca"] and v["licenca"].get("uso_comercial")]
    if not vs:
        return None
    import os
    nome = os.environ.get("PLANETIA_VOZ", "cadu")
    pref = [v for v in vs if nome in v["modelo"].name] or vs
    return pref[0]


def _carregar(modelo):
    import warnings; warnings.filterwarnings("ignore", category=DeprecationWarning)
    from piper import PiperVoice  # noqa: import tardio — só quem narra precisa da Piper
    return PiperVoice.load(str(modelo))


def sintetizar(voz, texto, destino, velocidade=1.0):
    """Sintetiza uma fala, recorta silêncios das pontas e devolve (audio_48k_mono, duracao_s)."""
    from piper import SynthesisConfig
    bruto = Path(destino).with_suffix(".22k.wav")
    with wave.open(str(bruto), "wb") as w:
        voz.synthesize_wav(texto, w, syn_config=SynthesisConfig(length_scale=1 / velocidade, noise_scale=0.5, noise_w_scale=0.333))
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", str(bruto), "-af",
                        "highpass=f=80,acompressor=threshold=-20dB:ratio=3:attack=5:release=80,"
                        "equalizer=f=3000:t=q:w=1.2:g=2.5,"
                        # silêncio só nas pontas (o areverse evita cortar as pausas dentro da frase)
                        "silenceremove=start_periods=1:start_threshold=-50dB,areverse,"
                        "silenceremove=start_periods=1:start_threshold=-50dB,areverse,apad=pad_dur=0.04",
                        "-ar", str(SR), "-ac", "1", "-f", "s16le", "-"], capture_output=True, check=True)
    bruto.unlink()
    x = np.frombuffer(r.stdout, dtype=np.int16).astype(np.float32) / 32768
    return x, len(x) / SR


def palavras(texto, a, dur):
    """Tempo estimado de cada palavra, proporcional ao número de letras (pausas maiores após pontuação)."""
    ws = texto.split()
    peso = [len(re.sub(r"\W", "", w)) + 2 + (3 if re.search(r"[.,!?…:;]$", w) else 0) for w in ws]
    tot = sum(peso); t = a; out = []
    for w, p in zip(ws, peso):
        out.append({"w": w, "a": round(t, 3)}); t += dur * p / tot
    return out


def narrar(falas, pasta, velocidade=1.0):
    """falas: [{"t": início_s, "texto": str, "y": posição_da_legenda_px}] → (faixa 48 kHz, legendas, relatório)."""
    v = voz_padrao()
    if not v:
        return None, [], {"narracao": "desativada: nenhuma voz pt-BR com licença de uso comercial instalada em vozes/"}
    voz = _carregar(v["modelo"])
    pasta.mkdir(parents=True, exist_ok=True)
    fim = max(f["t"] for f in falas) + 8
    faixa = np.zeros(int(SR * fim), np.float32); legendas = []
    for i, f in enumerate(falas):
        x, dur = sintetizar(voz, f.get("fala", f["texto"]), pasta / f"fala{i:02d}.wav", velocidade)
        a = int(SR * f["t"]); faixa[a:a + len(x)] += x
        legendas.append({"k": i, "a": f["t"], "b": round(f["t"] + dur + 0.25, 3), "dur": round(dur, 3),
                         "y": f.get("y", 1400), "txt": f["texto"], "p": palavras(f["texto"], f["t"], dur)})
    for l1, l2 in zip(legendas, legendas[1:]):
        if l1["a"] + l1["dur"] > l2["a"] - 0.05:
            raise SystemExit(f"falas sobrepostas: '{l1['txt']}' termina em {l1['a'] + l1['dur']:.2f}s e a próxima começa em {l2['a']}s")
        l1["b"] = min(l1["b"], l2["a"] - 0.02)
    return faixa, legendas, {"narracao": "Piper (local, gratuita)", "voz": v["modelo"].stem, "licenca_voz": v["licenca"]}


def srt(legendas, destino):
    def ts(s):
        h, r = divmod(s, 3600); m, r = divmod(r, 60)
        return f"{int(h):02d}:{int(m):02d}:{int(r):02d},{int(round((r - int(r)) * 1000)):03d}"
    destino.write_text("\n".join(f"{i + 1}\n{ts(l['a'])} --> {ts(l['b'])}\n{l['txt']}\n" for i, l in enumerate(legendas)), encoding="utf-8")


CSS_LEGENDA = """
#leg{position:absolute;left:70px;right:70px;text-align:center;z-index:60;opacity:0;font-family:var(--texto);font-weight:700;
 font-size:46px;line-height:1.32;color:#fff;text-wrap:balance}
#leg>span{background:rgba(12,12,14,.78);padding:10px 24px;border-radius:16px;-webkit-box-decoration-break:clone;box-decoration-break:clone}
#leg i{font-style:normal;transition:none}
"""

JS_LEGENDA = r"""
function legenda(t){const el=document.getElementById('leg');if(!el)return;
 const c=LEG.find(c=>t>=c.a&&t<c.b); if(!c){el.style.opacity=0;return}
 if(el.dataset.k!=c.k){el.innerHTML='<span>'+c.p.map((w,i)=>`<i id=lw${i}>${w.w}</i>`).join(' ')+'</span>';el.dataset.k=c.k;el.style.top=c.y+'px'}
 el.style.opacity=Math.max(0,Math.min(1,(t-c.a)/0.1,(c.b-t)/0.12));
 c.p.forEach((w,i)=>{const nx=c.p[i+1]?c.p[i+1].a:c.a+c.dur;const e=document.getElementById('lw'+i);
  e.style.color=(t>=w.a&&t<nx)?'#FFD84D':'#fff'; e.style.opacity=t>=w.a?1:.72})}
"""


def camada_legendas(legendas):
    """HTML/CSS/JS para queimar as legendas na animação (o navegador desenha, com as fontes do Reel)."""
    seguro = [dict(l, p=[dict(w, w=w["w"].replace("&", "&amp;").replace("<", "&lt;")) for w in l["p"]]) for l in legendas]
    return CSS_LEGENDA, "<div id=leg></div>", f"const LEG={json.dumps(seguro, ensure_ascii=False)};\n{JS_LEGENDA}"


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "vozes":
        for v in vozes():
            print(v["modelo"].name, json.dumps(v["licenca"], ensure_ascii=False))
        print("(nenhuma)" if not vozes() else "")
    elif len(sys.argv) > 3 and sys.argv[1] == "testar":
        v = voz_padrao() or sys.exit("nenhuma voz instalada")
        x, d = sintetizar(_carregar(v["modelo"]), sys.argv[2], sys.argv[3])
        with wave.open(sys.argv[3], "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR); w.writeframes((np.clip(x, -1, 1) * 32767).astype(np.int16).tobytes())
        print(f"{d:.2f} s")
    else:
        print(__doc__)
