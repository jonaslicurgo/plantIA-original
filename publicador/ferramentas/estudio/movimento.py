#!/usr/bin/env python3
"""Reels com movimento, trilha original, efeitos sonoros e cortes no tempo da música.

    python3 movimento.py SAIDA --repo … --telas … --fontes … --audio PASTA_TRILHAS(musica.py)

Cada Reel é uma animação HTML com uma função render(t) determinística; o navegador gera quadro a quadro (30 qps),
o ffmpeg monta o vídeo H.264 1080×1920 com áudio AAC 48 kHz: trilha original + efeitos sintetizados (originais),
mixados e normalizados para −14 LUFS, pico real ≤ −1 dBTP.
"""
import argparse, json, shutil, subprocess, sys, wave
from pathlib import Path
import numpy as np
from PIL import Image

AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI))
import identidade as ID  # noqa: E402

SR = 48000
FPS = 30


# ---------------- efeitos sonoros sintetizados (originais) ----------------
def _env(n, ataque, queda):
    a = int(n * ataque); e = np.ones(n)
    e[:a] = np.linspace(0, 1, a) if a else 1
    e[a:] = np.linspace(1, 0, n - a) ** queda
    return e


def _passa_banda(x, f0, f1, q=0.7):
    """Filtro de estado variável com frequência central variando de f0 a f1."""
    fc = np.geomspace(f0, f1, len(x)); y = np.zeros_like(x); lp = bp = 0.0
    for i, v in enumerate(x):
        f = 2 * np.sin(np.pi * fc[i] / SR)
        hp = v - lp - q * bp; bp += f * hp; lp += f * bp; y[i] = bp
    return y / (np.abs(y).max() + 1e-9)


def whoosh(d=0.45, f0=300, f1=4000):
    n = int(SR * d); rng = np.random.default_rng(7)
    return 0.55 * _passa_banda(rng.standard_normal(n), f0, f1, 0.5) * _env(n, 0.55, 1.6)


def obturador():
    n = int(SR * 0.16); rng = np.random.default_rng(3); x = np.zeros(n)
    for ini, dur, g in ((0, 0.012, 1.0), (0.055, 0.03, 0.8)):
        a, b = int(SR * ini), int(SR * (ini + dur)); r = rng.standard_normal(b - a)
        x[a:b] += g * r * np.exp(-np.linspace(0, 6, b - a))
    t = np.arange(n) / SR; x += 0.35 * np.sin(2 * np.pi * 90 * t) * np.exp(-t * 40)
    return 0.8 * x / np.abs(x).max()


def toque():
    t = np.arange(int(SR * 0.09)) / SR
    return 0.35 * np.sin(2 * np.pi * 1900 * t) * np.exp(-t * 70)


def brilho():
    t = np.arange(int(SR * 0.7)) / SR
    s = sum(a * np.sin(2 * np.pi * f * t) for f, a in ((1760, 0.5), (2637, 0.3), (3520, 0.18)))
    return 0.28 * s * np.exp(-t * 6)


def subida(d):
    n = int(SR * d); rng = np.random.default_rng(11)
    return 0.22 * _passa_banda(rng.standard_normal(n), 200, 6000, 0.8) * np.linspace(0, 1, n) ** 2


def ler_wav(p):
    with wave.open(str(p)) as w:
        x = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).reshape(-1, w.getnchannels()).astype(np.float32) / 32768
    return x


def mixar(trilha, efeitos, dur, saida):
    m = ler_wav(trilha)[: int(SR * dur)]
    if len(m) < int(SR * dur):
        m = np.vstack([m, np.zeros((int(SR * dur) - len(m), 2), np.float32)])
    fx = np.zeros_like(m)
    gerar = {"whoosh": whoosh, "obturador": obturador, "toque": toque, "brilho": brilho}
    for t, nome, ganho, *arg in efeitos:
        s = subida(arg[0]) if nome == "subida" else gerar[nome]()
        a = int(SR * t); b = min(len(fx), a + len(s))
        fx[a:b] += (ganho * s[: b - a])[:, None]
    f = int(SR * 0.8)
    m[-f:] *= np.linspace(1, 0, f)[:, None]
    mix = m + fx
    pcm = (np.clip(mix, -1, 1) * 32767).astype(np.int16)
    bruto = saida.with_suffix(".bruto.wav")
    with wave.open(str(bruto), "wb") as w:
        w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR); w.writeframes(pcm.tobytes())
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(bruto), "-af", "loudnorm=I=-14:TP=-1.5:LRA=9",
                    "-ar", str(SR), str(saida)], check=True)
    bruto.unlink()


# ---------------- animação ----------------
JS_BASE = r"""
const C=(x)=>Math.max(0,Math.min(1,x));
const seg=(t,a,b)=>C((t-a)/(b-a));
const out=(x)=>1-Math.pow(1-x,3);
const inout=(x)=>x<.5?4*x*x*x:1-Math.pow(-2*x+2,3)/2;
const mola=(x)=>{x=C(x);return 1-Math.cos(x*Math.PI*2.2)*Math.exp(-x*5.5)};
const $=(id)=>document.getElementById(id);
const S=(id,o)=>{const e=$(id);if(!e)return;for(const k in o)e.style[k]=o[k]};
const vis=(id,t,a,b)=>S(id,{opacity:(t>=a&&t<b)?1:0});
function linha(id,t,a){const x=out(seg(t,a,a+.45));S(id,{transform:`translateY(${(1-x)*115}%)`})}
function grao(t){S('grao',{backgroundPosition:`${(t*997)%300}px ${(t*631)%300}px`})}
"""

CSS_BASE = r"""
.cena{position:absolute;inset:0;overflow:hidden;opacity:0}
.foto{position:absolute;inset:-4%;background-size:cover;background-position:center;filter:contrast(1.06) saturate(1.08)}
.vinheta{position:absolute;inset:0;background:radial-gradient(ellipse at center,transparent 45%,rgba(0,0,0,.55) 100%);pointer-events:none}
.escuro{position:absolute;inset:0;background:linear-gradient(180deg,rgba(0,0,0,.25) 0%,transparent 30%,transparent 50%,rgba(0,0,0,.72) 100%)}
.luz{position:absolute;width:1400px;height:1400px;border-radius:50%;background:radial-gradient(circle,rgba(255,170,60,.55),rgba(255,120,40,0) 65%);mix-blend-mode:screen}
#grao{position:absolute;inset:0;background-image:url(assets/grao.png);opacity:.07;mix-blend-mode:overlay;pointer-events:none;z-index:50}
.marca{position:absolute;top:84px;left:72px;z-index:40;white-space:nowrap}
.cta{white-space:nowrap}
.mask{overflow:hidden;display:block;padding-bottom:.08em}.mask>span{display:inline-block;will-change:transform}
.visor i{position:absolute;width:120px;height:120px;border:9px solid #fff}
.flash{position:absolute;inset:0;background:#fff;opacity:0;z-index:45}
.cartao{position:absolute;left:130px;width:820px;height:1060px;border-radius:46px;overflow:hidden;background:#fff;
  box-shadow:0 40px 90px rgba(0,0,0,.35);border:10px solid #fff}
.cartao .pg{position:absolute;left:0;top:0;width:100%}
.ctela{position:absolute;left:0;right:0;bottom:0;background:rgba(255,255,255,.94);color:#333;font-size:17px;line-height:1.3;padding:9px 20px;border-top:1px solid #ddd}
.realce{position:absolute;border:7px solid var(--a1);border-radius:24px;opacity:0}
.tag{display:inline-block;background:var(--a1);color:#fff;font-weight:700;padding:14px 26px;border-radius:16px;font-size:38px}
.cred{position:absolute;left:72px;bottom:250px;font-size:20px;color:#fff;opacity:.85;text-shadow:0 1px 3px rgba(0,0,0,.8);z-index:30}
"""


def html_reel(par, paleta, corpo, js, extra=None):
    """extra = (css, html, js) de camadas adicionais, como as legendas; o JS extra pode definir legenda(t)."""
    ec, eh, ej = extra or ("", "", "")
    return (f"<!doctype html><html lang=pt-BR><head><meta charset=utf-8><style>{ID.css_fontes(par)}\n{ID.css_paleta(paleta)}\n"
            f"{ID.BASE.replace('{W}', '1080').replace('{H}', '1920')}\n{CSS_BASE}\n{ec}</style></head><body>{corpo}{eh}"
            f"<div id=grao></div><script>{JS_BASE}\n{js}\n{ej}\n"
            f"const _base=render;window.render=(t)=>{{_base(t);if(typeof legenda==='function')legenda(t)}};</script></body></html>")


def cred(ft):
    return f"Foto: {ID.e(ft['autor'])} · {ID.e(ft['licenca'])}"


def reel_calendula(m, b):
    """100 BPM: tempo = 0,6 s; compasso = 2,4 s."""
    f, tl = m["foto"], m["tela"]
    corpo = f"""
<div class=cena id=c1><div class="foto" id=f1 style="background-image:url({f['arquivo']})"></div><div class=escuro></div>
 <div class=luz id=luz1></div><div class=vinheta></div>
 <div style="position:absolute;left:72px;right:72px;bottom:430px;font-family:var(--titulo);font-weight:700;font-size:132px;line-height:.98;color:#fff;letter-spacing:-3px">
  <span class=mask><span id=l1>Essa flor</span></span><span class=mask><span id=l2>laranja</span></span>
  <span class=mask><span id=l3 style="background:var(--a1);padding:0 18px">tem nome.</span></span></div>
 <div class=cred>{cred(f)}</div></div>
<div class=cena id=c2><div class="foto" id=f2 style="background-image:url({f['arquivo']})"></div><div class=vinheta></div>
 <div class=visor id=visor style="position:absolute;left:150px;top:520px;width:780px;height:880px">
  <i id=v1 style="left:0;top:0;border-right:0;border-bottom:0"></i><i id=v2 style="right:0;top:0;border-left:0;border-bottom:0"></i>
  <i id=v3 style="left:0;bottom:0;border-right:0;border-top:0"></i><i id=v4 style="right:0;bottom:0;border-left:0;border-top:0"></i>
  <div id=foco style="position:absolute;left:310px;top:360px;width:160px;height:160px;border:4px solid #FFD84D;border-radius:12px"></div></div>
 <div style="position:absolute;top:250px;left:0;right:0;text-align:center;color:#fff;font-weight:700;font-size:54px;text-shadow:0 2px 12px rgba(0,0,0,.6)" id=dica>Aponte e fotografe</div>
 <div style="position:absolute;bottom:260px;left:50%;width:150px;height:150px;margin-left:-75px;border-radius:50%;border:9px solid #fff;background:rgba(255,255,255,.25)" id=botao></div>
 <div class=flash id=flash1></div></div>
<div class=cena id=c3 style="background:var(--bg)">
 <div style="position:absolute;top:250px;left:72px;right:72px;font-family:var(--titulo);font-weight:700;font-size:84px;line-height:1.02;letter-spacing:-2px;color:var(--ink)">
  <span class=mask><span id=t1>O app sugere o nome</span></span><span class=mask><span id=t2 style="color:var(--a1)">e abre a ficha.</span></span></div>
 <div class=cartao id=card style="top:580px"><img class=pg id=pg src="{tl}"><div class=realce id=rl style="left:20px;top:{b['realce'][0]}px;width:760px;height:{b['realce'][1]}px"></div><div class=ctela>{m['tela_cred']}</div></div></div>
<div class=cena id=c4 style="background:var(--a2)">
 <div style="position:absolute;left:72px;right:72px;top:470px;font-family:var(--titulo);font-weight:700;color:#fff;letter-spacing:-3px">
  <span class=mask style="font-size:150px;line-height:1"><span id=k1>Calêndula</span></span>
  <span class=mask style="font-size:58px;font-family:var(--texto);font-style:italic;font-weight:400;letter-spacing:0"><span id=k2>Calendula officinalis</span></span>
  <span class=mask style="font-size:72px;line-height:1.08;margin-top:60px"><span id=k3>família <b style="background:#fff;color:var(--a2);padding:0 14px">Asteraceae</b></span></span>
  <span class=mask style="font-size:72px;line-height:1.08"><span id=k4>a mesma da camomila</span></span>
  <span class=mask style="font-size:72px;line-height:1.08"><span id=k5>e do girassol.</span></span></div></div>
<div class=cena id=c5 style="background:var(--bg);text-align:center">
 <img src="assets/simbolo.png" id=logo style="position:absolute;left:50%;top:430px;width:260px;height:260px;margin-left:-130px;border-radius:40px">
 <div style="position:absolute;left:60px;right:60px;top:760px;font-family:var(--titulo);font-weight:700;font-size:92px;line-height:1.02;letter-spacing:-2px;color:var(--ink)">
  <span class=mask><span id=e1>Tire uma foto.</span></span><span class=mask><span id=e2 style="color:var(--a1)">Descubra a planta.</span></span></div>
 <div id=e3 style="position:absolute;left:0;right:0;top:1000px;font-size:44px;color:var(--ink)">Experimente grátis o <span style="white-space:nowrap">PLANET-IA</span>.</div>
 <div id=e4 style="position:absolute;left:50%;top:1110px;transform:translateX(-50%)"><span class=cta style="font-size:52px;padding:28px 56px">Link na bio</span></div></div>
<div class=marca id=mk>{ID.marca('inherit')}</div>"""
    js = """
function render(t){grao(t);
 vis('c1',t,0,2.4); vis('c2',t,2.4,4.8); vis('c3',t,4.8,9.6); vis('c4',t,9.6,12.0); vis('c5',t,12.0,99);
 S('mk',{color:(t>=4.8&&t<9.6)||t>=12?'var(--ink)':'#fff'});
 // 1 · gancho: aproximação lenta e luz passando
 S('f1',{transform:`scale(${1.16-0.08*inout(seg(t,0,2.4))}) translateY(${-20*seg(t,0,2.4)}px)`});
 S('luz1',{left:`${-700+1500*inout(seg(t,0,2.4))}px`,top:'-300px',opacity:.9*Math.sin(Math.PI*seg(t,0,2.4))});
 linha('l1',t,0.6); linha('l2',t,1.2); linha('l3',t,1.8);
 // 2 · visor: entrada com zoom (no tempo forte), cantos se fecham, foco pulsa, obturador no tempo 3,6
 const z=out(seg(t,2.4,2.75)); S('f2',{transform:`scale(${1.55-0.25*z})`,filter:`blur(${(1-z)*14}px) contrast(1.06) saturate(1.08)`});
 const k=mola(seg(t,2.5,3.1)); const d=(1-k)*140;
 S('v1',{transform:`translate(${-d}px,${-d}px)`});S('v2',{transform:`translate(${d}px,${-d}px)`});
 S('v3',{transform:`translate(${-d}px,${d}px)`});S('v4',{transform:`translate(${d}px,${d}px)`});
 S('foco',{transform:`scale(${1+0.25*Math.max(0,Math.sin((t-3.0)*Math.PI/0.3))*seg(t,3.0,3.6)})`,opacity:seg(t,2.9,3.0)});
 S('botao',{transform:`scale(${t>3.55&&t<3.75?0.86:1})`});
 S('flash1',{opacity:t<3.6?0:Math.max(0,1-(t-3.6)/0.35)});
 S('visor',{transform:`scale(${1-0.55*inout(seg(t,4.2,4.8))}) translateY(${-260*inout(seg(t,4.2,4.8))}px)`,opacity:1-seg(t,4.5,4.8)});
 S('dica',{opacity:seg(t,2.6,2.9)*(1-seg(t,4.2,4.5))});
 // 3 · tela real: sobe com mola, realce no nome, depois a ficha rola de verdade
 const c=mola(seg(t,4.8,5.5)); S('card',{transform:`translateY(${(1-c)*1500}px) rotate(${(1-c)*6}deg)`});
 linha('t1',t,5.1); linha('t2',t,5.4);
 S('rl',{opacity:seg(t,6.0,6.15)*(1-seg(t,7.0,7.2)),transform:`scale(${1.08-0.08*out(seg(t,6.0,6.3))})`});
 S('pg',{transform:`translateY(${-1150*inout(seg(t,7.2,9.3))}px)`});
 // 4 · tipografia cinética, uma linha por tempo
 const w=out(seg(t,9.6,9.85)); S('c4',{transform:`translateX(${(1-w)*1080}px)`,filter:`blur(${(1-w)*10}px)`});
 linha('k1',t,9.75); linha('k2',t,10.2); linha('k3',t,10.8); linha('k4',t,11.1); linha('k5',t,11.4);
 // 5 · fecho: logo com mola, frases no tempo, botão pulsa nos tempos fortes
 S('logo',{transform:`scale(${mola(seg(t,12.0,12.6))}) translateY(${-14*Math.sin((t-12)*Math.PI/1.2)}px) rotate(${2*Math.sin((t-12)*Math.PI/2.4)}deg)`});
 linha('e1',t,12.6); linha('e2',t,13.2); S('e3',{opacity:seg(t,13.8,14.1)});
 const p=t>14.4?0.06*Math.max(0,Math.cos(((t-14.4)%1.2)/1.2*Math.PI*2)):0;
 S('e4',{opacity:seg(t,13.8,14.0),transform:`translateX(-50%) scale(${mola(seg(t,13.8,14.3))*(1+p)})`});
}"""
    fx = [(0.1, "subida", 0.9, 2.3), (1.8, "brilho", 0.8), (2.4, "whoosh", 0.9), (3.6, "obturador", 1.0),
          (4.2, "whoosh", 0.6), (4.8, "whoosh", 0.8), (6.0, "toque", 0.9), (7.2, "toque", 0.6), (9.6, "whoosh", 0.9),
          (12.0, "brilho", 0.7), (13.8, "toque", 0.8)]
    return corpo, js, fx, 17.4


def reel_duas(m, b):
    """112 BPM: tempo ≈ 0,536 s; compasso ≈ 2,143 s."""
    fa, fb, ta, tb = m["fa"], m["fb"], m["ta"], m["tb"]
    T = 60 / 112; B = 4 * T
    corpo = f"""
<div class=cena id=c1 style="background:var(--bg)">
 <div style="position:absolute;left:72px;right:72px;top:250px;font-family:var(--titulo);font-size:140px;line-height:.95;letter-spacing:-4px;color:var(--ink)">
  <span class=mask><span id=a1>Duas plantas</span></span><span class=mask><span id=a2>comuns.</span></span>
  <span class=mask><span id=a3 style="color:var(--a1)">Duas fichas.</span></span></div>
 <div id=pa style="position:absolute;left:90px;top:900px;width:430px;height:560px;border:12px solid #fff;border-radius:18px;box-shadow:0 30px 70px rgba(0,0,0,.3);background:url({fa['arquivo']}) center/cover"></div>
 <div id=pb style="position:absolute;left:560px;top:960px;width:430px;height:560px;border:12px solid #fff;border-radius:18px;box-shadow:0 30px 70px rgba(0,0,0,.3);background:url({fb['arquivo']}) center/cover"></div></div>
<div class=cena id=c2><div class=foto id=fa style="background-image:url({fa['arquivo']})"></div><div class=escuro></div><div class=vinheta></div>
 <div style="position:absolute;left:72px;right:72px;bottom:470px;font-family:var(--titulo);font-size:112px;line-height:.98;color:#fff;letter-spacing:-3px">
  <span class=mask><span id=b1>Essa, florida</span></span><span class=mask><span id=b2>no paredão…</span></span></div>
 <div id=b3 style="position:absolute;left:72px;bottom:350px"><span class=tag>Babosa</span></div><div class=cred>{cred(fa)}</div></div>
<div class=cena id=c3><div class=foto id=fb style="background-image:url({fb['arquivo']})"></div><div class=escuro></div><div class=vinheta></div>
 <div style="position:absolute;left:72px;right:72px;bottom:470px;font-family:var(--titulo);font-size:112px;line-height:.98;color:#fff;letter-spacing:-3px">
  <span class=mask><span id=d1>E essa, que brota</span></span><span class=mask><span id=d2 style="background:var(--a1);padding:0 16px">em qualquer canto?</span></span></div>
 <div id=d3 style="position:absolute;left:72px;bottom:350px"><span class=tag>Beldroega</span></div><div class=cred>{cred(fb)}</div></div>
<div class=cena id=cv style="pointer-events:none;z-index:20">
 <div class=visor id=visor style="position:absolute;left:150px;top:340px;width:780px;height:680px">
  <i id=v1 style="left:0;top:0;border-right:0;border-bottom:0"></i><i id=v2 style="right:0;top:0;border-left:0;border-bottom:0"></i>
  <i id=v3 style="left:0;bottom:0;border-right:0;border-top:0"></i><i id=v4 style="right:0;bottom:0;border-left:0;border-top:0"></i></div>
 <div class=flash id=flash></div></div>
<div class=cena id=c4 style="background:var(--bg)">
 <div style="position:absolute;top:250px;left:72px;right:72px;font-family:var(--titulo);font-size:92px;line-height:1;letter-spacing:-2px;color:var(--ink)">
  <span class=mask style="font-size:52px;letter-spacing:0"><span id=g0>O app sugere:</span></span><span class=mask><span id=g1><span style="color:var(--a1)">babosa.</span></span></span></div>
 <div class=cartao id=ka style="top:480px"><img class=pg src="{ta}"><div class=realce id=ra style="left:20px;top:{b['realce'][0]}px;width:760px;height:{b['realce'][1]}px"></div><div class=ctela>{m['ta_cred']}</div></div></div>
<div class=cena id=c5 style="background:var(--bg)">
 <div style="position:absolute;top:250px;left:72px;right:72px;font-family:var(--titulo);font-size:92px;line-height:1;letter-spacing:-2px;color:var(--ink)">
  <span class=mask style="font-size:52px;letter-spacing:0"><span id=h0>O app sugere:</span></span><span class=mask><span id=h1><span style="color:var(--a1)">beldroega.</span></span></span></div>
 <div class=cartao id=kb style="top:480px"><img class=pg src="{tb}"><div class=realce id=rb style="left:20px;top:{b['realce'][0]}px;width:760px;height:{b['realce'][1]}px"></div><div class=ctela>{m['tb_cred']}</div></div></div>
<div class=cena id=c6 style="background:var(--a1);text-align:center">
 <img src="assets/simbolo.png" id=logo style="position:absolute;left:50%;top:400px;width:240px;height:240px;margin-left:-120px;border-radius:40px">
 <div style="position:absolute;left:60px;right:60px;top:720px;font-family:var(--titulo);font-size:108px;line-height:.98;letter-spacing:-3px;color:#fff">
  <span class=mask><span id=z1>Qual é a planta</span></span><span class=mask><span id=z2 style="color:var(--a2)">da sua casa?</span></span></div>
 <div id=z3 style="position:absolute;left:0;right:0;top:1060px;font-size:46px;color:#fff">Tire uma foto e descubra com o <span style="white-space:nowrap">PLANET-IA</span>.</div>
 <div id=z4 style="position:absolute;left:50%;top:1200px;transform:translateX(-50%)"><span class=cta style="background:#fff;color:var(--a1);font-size:52px;padding:28px 56px">Teste grátis no link</span></div></div>
<div class=marca id=mk>{ID.marca('inherit')}</div>"""
    js = f"""
const T={T},B={B};
function render(t){{grao(t);
 vis('c1',t,0,B); vis('c2',t,B,3*B); vis('c4',t,3*B,4*B); vis('c3',t,4*B,6*B); vis('c5',t,6*B,7*B); vis('c6',t,7*B,99);
 vis('cv',t,2*B,3*B+0.01); if(t>=5*B&&t<6*B+0.01) S('cv',{{opacity:1}});
 S('mk',{{color:((t>=B&&t<3*B)||(t>=4*B&&t<6*B)||t>=7*B)?'#fff':'var(--ink)'}});
 const pa=mola(seg(t,0.05,0.7)),pb=mola(seg(t,0.3,0.95));
 S('pa',{{transform:`translateY(${{(1-pa)*900}}px) rotate(${{-6+(1-pa)*-10}}deg)`}}); S('pb',{{transform:`translateY(${{(1-pb)*900}}px) rotate(${{5+(1-pb)*10}}deg)`}});
 linha('a1',t,T); linha('a2',t,2*T); linha('a3',t,3*T);
 // babosa: revelação por cortina vertical, aproximação lenta
 const r=inout(seg(t,B,B+0.45)); S('c2',{{clipPath:`inset(${{(1-r)*100}}% 0 0 0)`}});
 S('fa',{{transform:`scale(${{1.14-0.1*seg(t,B,3*B)}}) translateY(${{40*seg(t,B,3*B)}}px)`}});
 linha('b1',t,B+T); linha('b2',t,B+2*T); S('b3',{{transform:`scale(${{mola(seg(t,B+3*T,B+3*T+0.5))}})`}});
 // visor + obturador (babosa no compasso 3, beldroega no compasso 6)
 for(const [ini] of [[2*B],[5*B]]){{ if(t>=ini&&t<ini+B){{
   const k=mola(seg(t,ini,ini+0.6)),d=(1-k)*150;
   S('v1',{{transform:`translate(${{-d}}px,${{-d}}px)`}});S('v2',{{transform:`translate(${{d}}px,${{-d}}px)`}});
   S('v3',{{transform:`translate(${{-d}}px,${{d}}px)`}});S('v4',{{transform:`translate(${{d}}px,${{d}}px)`}});
   S('flash',{{opacity:t<ini+2*T?0:Math.max(0,1-(t-ini-2*T)/0.35)}});
   S('visor',{{opacity:1-seg(t,ini+3*T,ini+B)}}); }} }}
 if(t>=2*B&&t<3*B) S('c2',{{opacity:1}});
 if(t>=5*B&&t<6*B) S('c3',{{opacity:1}});
 S('fb',{{transform:`translateX(${{(1-out(seg(t,4*B,4*B+0.35)))*700}}px) scale(${{1.12-0.08*seg(t,4*B,6*B)}})`,filter:`blur(${{(1-out(seg(t,4*B,4*B+0.35)))*12}}px) contrast(1.06) saturate(1.08)`}});
 linha('d1',t,4*B+T); linha('d2',t,4*B+2*T); S('d3',{{transform:`scale(${{mola(seg(t,4*B+3*T,4*B+3*T+0.5))}})`}});
 // telas reais com mola + realce no nome
 const ca=mola(seg(t,3*B,3*B+0.6)); S('ka',{{transform:`translateY(${{(1-ca)*1500}}px) rotate(${{(1-ca)*-5}}deg)`}});
 linha('g0',t,3*B+0.1); linha('g1',t,3*B+0.35); S('ra',{{opacity:seg(t,3*B+2*T,3*B+2*T+0.12),transform:`scale(${{1.08-0.08*out(seg(t,3*B+2*T,3*B+2*T+0.3))}})`}});
 const cb=mola(seg(t,6*B,6*B+0.6)); S('kb',{{transform:`translateY(${{(1-cb)*1500}}px) rotate(${{(1-cb)*5}}deg)`}});
 linha('h0',t,6*B+0.1); linha('h1',t,6*B+0.35); S('rb',{{opacity:seg(t,6*B+2*T,6*B+2*T+0.12),transform:`scale(${{1.08-0.08*out(seg(t,6*B+2*T,6*B+2*T+0.3))}})`}});
 // fecho no compasso 8, acorde final em 8B
 S('c6',{{clipPath:`circle(${{out(seg(t,7*B,7*B+0.5))*150}}% at 50% 50%)`}});
 S('logo',{{transform:`scale(${{mola(seg(t,7*B+0.1,7*B+0.7))}}) translateY(${{-14*Math.sin((t-7*B)*Math.PI/(2*T))}}px) rotate(${{2*Math.sin((t-7*B)*Math.PI/(4*T))}}deg)`}});
 linha('z1',t,7*B+T); linha('z2',t,7*B+2*T); S('z3',{{opacity:seg(t,7*B+3*T,7*B+3*T+0.3)}});
 const p=t>8*B?0.06*Math.max(0,Math.cos(((t-8*B)%(2*T))/(2*T)*Math.PI*2)):0;
 S('z4',{{opacity:seg(t,8*B-0.1,8*B),transform:`translateX(-50%) scale(${{mola(seg(t,8*B-0.1,8*B+0.4))*(1+p)}})`}});
}}"""
    fx = [(B, "whoosh", 0.9), (2 * B + 2 * T, "obturador", 1.0), (3 * B, "whoosh", 0.8), (3 * B + 2 * T, "toque", 0.9),
          (4 * B, "whoosh", 1.0), (5 * B + 2 * T, "obturador", 1.0), (6 * B, "whoosh", 0.8), (6 * B + 2 * T, "toque", 0.9),
          (7 * B, "whoosh", 0.9), (8 * B, "brilho", 0.8)]
    return corpo, js, fx, 18.8


RENDER_JS = r"""
const { chromium } = require('playwright');
(async () => {
  const [html, pasta, dur, fps] = [process.argv[2], process.argv[3], +process.argv[4], +process.argv[5]];
  const b = await chromium.launch(); const p = await b.newPage({ viewport: { width: 1080, height: 1920 } });
  await p.goto('file://' + html); await p.evaluate(() => document.fonts.ready); await p.waitForTimeout(500);
  const n = Math.round(dur * fps);
  for (let i = 0; i < n; i++) {
    await p.evaluate((t) => window.render(t), i / fps);
    await p.screenshot({ path: `${pasta}/q${String(i).padStart(4, '0')}.jpg`, type: 'jpeg', quality: 93 });
  }
  await b.close();
})();
"""


PLANOS = {
    "09-reel-calendula": {"par": "syne+bricolage", "paleta": "rosa-vinho", "fn": reel_calendula, "trilha": "trilha-calendula",
                          "bpm": 100, "capa_s": 2.25, "fotos": {"foto": "calendula-officinalis"},
                          "telas": {"tela": "calendula-officinalis_full.png"}},
    "10-reel-duas-fichas": {"par": "archivo+space", "paleta": "lilas-violeta", "fn": reel_duas, "trilha": "trilha-duas-fichas",
                            "bpm": 112, "capa_s": 3.9, "fotos": {"fa": "aloe-vera", "fb": "portulaca-oleracea"},
                            "telas": {"ta": "aloe-vera_full.png", "tb": "portulaca-oleracea_full.png"}},
}


def preparar(rid, out, repo, telas, fontes):
    """Monta a pasta do Reel (fontes, fotos, telas). Devolve (pasta, corpo, js, efeitos, duração, plano)."""
    pl = PLANOS[rid]; reg = json.loads((AQUI / "fotos/fotos.json").read_text())
    d = out / rid; (d / "assets").mkdir(parents=True, exist_ok=True); (d / "fontes").mkdir(exist_ok=True)
    t1, x1, m1 = ID.FONTES[pl["par"]]
    for fam in {t1, x1, m1} - {None}:
        for arq in (fontes / fam / "files").glob(f"{fam}-latin-*-*.woff2"):
            shutil.copy(arq, d / "fontes" / arq.name)
    shutil.copy(repo / "plantia/static/pwa/planet-ia-512.png", d / "assets/simbolo.png")
    rng = np.random.default_rng(5)
    Image.fromarray(rng.integers(0, 255, (300, 300), dtype=np.uint8), "L").save(d / "assets/grao.png")
    m = {}
    for k, sid in pl["fotos"].items():
        shutil.copy(AQUI / reg[sid]["arquivo"], d / f"assets/{sid}.jpg")
        m[k] = dict(reg[sid], arquivo=f"assets/{sid}.jpg")
    for k, arq in pl["telas"].items():
        im = Image.open(telas / arq).convert("RGB"); im = im.crop((0, 0, 1170, min(im.height, 4200)))
        im.resize((800, int(im.height * 800 / 1170))).save(d / f"assets/{k}.png"); m[k] = f"assets/{k}.png"
    cat = json.loads((repo / "plantia/data/botanical_catalog.json").read_text())
    cat = {p["id"]: p for p in (cat if isinstance(cat, list) else next(iter(cat.values())))}
    creditos_telas = []
    for k, arq in pl["telas"].items():
        f = cat[arq.split("_")[0]]["photo"]
        aut = f["author"] if len(f["author"]) < 70 else "MidgleyDJ e outros (Wikimedia Commons)"
        m[k + "_cred"] = ID.e(f"Foto da ficha: {aut} · {f['license']}")
        creditos_telas.append({"autor": f["author"], "licenca": f["license"], "fonte": f["source"], "uso": "foto dentro da tela do app"})
    corpo, js, fx, dur = pl["fn"](m, {"realce": [392, 262]})
    return d, corpo, js, fx, dur, dict(pl, fotos_usadas=[reg[s] for s in pl["fotos"].values()] + creditos_telas)


def quadros(d, corpo, js, dur, pl, extra=None):
    """Escreve reel.html e gera os quadros JPEG (30 qps) com o navegador."""
    q = d / "quadros-video"; shutil.rmtree(q, ignore_errors=True); q.mkdir()
    h = d / "reel.html"; h.write_text(html_reel(pl["par"], pl["paleta"], corpo, js, extra))
    js_r = d / "_render.js"; js_r.write_text(RENDER_JS)
    subprocess.run(["node", str(js_r), str(h), str(q), str(dur), str(FPS)], check=True); js_r.unlink()
    return q


def exportar(q, audio, destino):
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-framerate", str(FPS), "-i", str(q / "q%04d.jpg"), "-i", str(audio),
                    "-c:v", "libx264", "-preset", "slow", "-crf", "17", "-pix_fmt", "yuv420p", "-profile:v", "high",
                    "-c:a", "aac", "-b:a", "256k", "-ar", "48000", "-shortest", "-movflags", "+faststart", str(destino)], check=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("saida"); ap.add_argument("--repo", type=Path, required=True); ap.add_argument("--telas", type=Path, required=True)
    ap.add_argument("--fontes", type=Path, required=True); ap.add_argument("--audio", type=Path, required=True)
    a = ap.parse_args(); out = Path(a.saida)
    reg = json.loads((AQUI / "fotos/fotos.json").read_text())
    planos = {
        "09-reel-calendula": ("syne+bricolage", "rosa-vinho", reel_calendula, "trilha-calendula",
                              {"foto": "calendula-officinalis"}, {"tela": "calendula-officinalis_full.png"}),
        "10-reel-duas-fichas": ("archivo+space", "lilas-violeta", reel_duas, "trilha-duas-fichas",
                                {"fa": "aloe-vera", "fb": "portulaca-oleracea"}, {"ta": "aloe-vera_full.png", "tb": "portulaca-oleracea_full.png"}),
    }
    for rid, (par, pal, fn, trilha, fotos, telas) in planos.items():
        d = out / rid; (d / "assets").mkdir(parents=True, exist_ok=True); (d / "fontes").mkdir(exist_ok=True)
        q = d / "quadros-video"; shutil.rmtree(q, ignore_errors=True); q.mkdir()
        t1, x1, m1 = ID.FONTES[par]
        for fam in {t1, x1, m1} - {None}:
            for arq in (a.fontes / fam / "files").glob(f"{fam}-latin-*-*.woff2"):
                shutil.copy(arq, d / "fontes" / arq.name)
        shutil.copy(a.repo / "plantia/static/pwa/planet-ia-512.png", d / "assets/simbolo.png")
        rng = np.random.default_rng(5)
        Image.fromarray(rng.integers(0, 255, (300, 300), dtype=np.uint8), "L").save(d / "assets/grao.png")
        m = {}
        for k, sid in fotos.items():
            shutil.copy(AQUI / reg[sid]["arquivo"], d / f"assets/{sid}.jpg")
            m[k] = dict(reg[sid], arquivo=f"assets/{sid}.jpg")
        for k, arq in telas.items():
            im = Image.open(a.telas / arq).convert("RGB"); im = im.crop((0, 0, 1170, min(im.height, 4200)))
            im.resize((800, int(im.height * 800 / 1170))).save(d / f"assets/{k}.png"); m[k] = f"assets/{k}.png"
        corpo, js, fx, dur = fn(m, {"realce": [392, 262]})
        h = d / "reel.html"; h.write_text(html_reel(par, pal, corpo, js))
        js_r = d / "_render.js"; js_r.write_text(RENDER_JS)
        subprocess.run(["node", str(js_r), str(h), str(q), str(dur), str(FPS)], check=True); js_r.unlink()
        mixar(a.audio / f"{trilha}.wav", fx, dur, d / "audio.wav")
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-framerate", str(FPS), "-i", str(q / "q%04d.jpg"), "-i", str(d / "audio.wav"),
                        "-c:v", "libx264", "-preset", "slow", "-crf", "17", "-pix_fmt", "yuv420p", "-profile:v", "high",
                        "-c:a", "aac", "-b:a", "256k", "-ar", "48000", "-shortest", "-movflags", "+faststart", str(d / "reel.mp4")], check=True)
        capa = {"09-reel-calendula": 2.25, "10-reel-duas-fichas": 3.9}[rid]  # quadro mais forte de cada Reel
        Image.open(q / f"q{round(capa * FPS):04d}.jpg").convert("RGB").save(d / "capa.jpg", quality=93)
        meta = json.loads((d / "peca.json").read_text()) if (d / "peca.json").exists() else {"id": rid}
        meta.update({"aprovada": False, "audio": {"trilha": f"{trilha} (composição original, FluidR3_GM sob licença MIT)",
                     "efeitos": "sintetizados (originais)", "loudness": "−14 LUFS, pico ≤ −1,5 dBTP"}})
        (d / "peca.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1))
        print(rid, "ok", dur, "s")


if __name__ == "__main__":
    main()
