"""Identidades visuais do estúdio PLANET-IA: paletas, pares de fontes e layouts.

Cada peça escolhe um layout, uma paleta e um par de fontes. O controle de variedade (variedade.py) impede que duas
peças do mesmo lote repitam qualquer um dos três, e que uma peça fique parecida demais com o histórico publicado.

Regra herdada da correção de 24/12/2026: nenhuma paleta usa o fundo verde-escuro do molde antigo (gerar.py).
"""
from html import escape

# fundo, tinta (texto), destaque, destaque 2, papel (cartões)
PALETAS = {
    "creme-laranja":   ("#F6EFE3", "#2B2118", "#E8731C", "#B8521A", "#FFFFFF"),
    "lilas-violeta":   ("#ECE6FF", "#1E1442", "#4B2FC9", "#FFD84D", "#FFFFFF"),
    "coral-terracota": ("#FBE3D6", "#3A1A12", "#C8553D", "#B23A23", "#FFFFFF"),
    "limao-tinta":     ("#FFF6C9", "#1C1A12", "#F2C200", "#2E5BFF", "#FFFFFF"),
    "areia-petroleo":  ("#EADBC8", "#0E2E2D", "#0E4D4A", "#D9A23B", "#FFF9F0"),
    "ceu-marinho":     ("#DCEEFF", "#0B2545", "#1E6FD9", "#FF7A59", "#FFFFFF"),
    "papel-kraft":     ("#D8C3A5", "#2F2419", "#8C3B2E", "#2F5D50", "#F7F1E6"),
    "branco-vermelho": ("#FFFFFF", "#111111", "#E63946", "#111111", "#F4F4F4"),
    "amarelo-preto":   ("#FFD60A", "#111111", "#111111", "#FFFFFF", "#FFFFFF"),
    "rosa-vinho":      ("#FFE4EC", "#3D0A1F", "#C2185B", "#7A1E48", "#FFFFFF"),
    "noite-dourado":   ("#14213D", "#F5F1E8", "#FCA311", "#E5E5E5", "#1F2E52"),
    "menta-ameixa":    ("#DDF7EE", "#2A1033", "#7B2CBF", "#0FA37F", "#FFFFFF"),
}

# par: fonte de título, fonte de texto, fonte manuscrita (opcional). Pacotes @fontsource (OFL-1.1).
FONTES = {
    "fraunces+space":     ("fraunces", "space-grotesk", None),
    "dmserif+bricolage":  ("dm-serif-display", "bricolage-grotesque", None),
    "archivo+plexmono":   ("archivo-black", "ibm-plex-mono", None),
    "playfair+space":     ("playfair-display", "space-grotesk", None),
    "syne+bricolage":     ("syne", "bricolage-grotesque", None),
    "bricolage+caveat":   ("bricolage-grotesque", "bricolage-grotesque", "caveat"),
    "fraunces+caveat":    ("fraunces", "bricolage-grotesque", "caveat"),
    "archivo+space":      ("archivo-black", "space-grotesk", None),
    "dmserif+plexmono":   ("dm-serif-display", "ibm-plex-mono", None),
    "syne+space":         ("syne", "space-grotesk", None),
    "dmserif+space":      ("dm-serif-display", "space-grotesk", None),
}
PESOS = {"fraunces": (400, 700), "dm-serif-display": (400,), "space-grotesk": (400, 700),
         "bricolage-grotesque": (400, 700, 800), "caveat": (400, 700), "archivo-black": (400,),
         "playfair-display": (400, 700), "ibm-plex-mono": (400, 700), "syne": (400, 700, 800)}


def css_fontes(par):
    t, x, m = FONTES[par]
    regras = []
    for fam in {t, x, m} - {None}:
        for peso in PESOS[fam]:
            for estilo in ("normal", "italic"):
                regras.append(f"@font-face{{font-family:'{fam}';src:url(fontes/{fam}-latin-{peso}-{estilo}.woff2) "
                              f"format('woff2');font-weight:{peso};font-style:{estilo}}}")
    return "\n".join(regras) + (f"\n:root{{--titulo:'{t}',serif;--texto:'{x}',sans-serif;"
                               f"--mao:'{m or x}',cursive}}")


def css_paleta(nome):
    bg, ink, a1, a2, pap = PALETAS[nome]
    return f":root{{--bg:{bg};--ink:{ink};--a1:{a1};--a2:{a2};--pap:{pap}}}"


e = lambda s: escape(str(s or "")).replace("PLANET-IA", '<span style="white-space:nowrap">PLANET-IA</span>')  # a marca nunca quebra no hífen


def marca(cor="var(--ink)"):
    return f'<div class="marca" style="color:{cor}"><img src="assets/simbolo.png">PLANET-IA</div>'


def credito(foto, cor="#fff", sombra=True):
    if not foto:
        return ""
    sh = "text-shadow:0 1px 3px rgba(0,0,0,.8);" if sombra else ""
    return f'<span class="cred" style="color:{cor};{sh}">Foto: {e(foto["autor"])} · {e(foto["licenca"])}</span>'


BASE = """*{margin:0;padding:0;box-sizing:border-box}
body{width:{W}px;height:{H}px;overflow:hidden;position:relative;background:var(--bg);color:var(--ink);font-family:var(--texto)}
.marca{display:flex;align-items:center;gap:14px;font-family:var(--texto);font-weight:700;font-size:32px;letter-spacing:.5px}
.marca img{width:56px;height:56px}
.cred{font-family:var(--texto),FreeSerif,sans-serif;font-size:17px;opacity:.85}
.cta{display:inline-block;background:var(--a1);color:var(--bg);font-weight:700;font-size:32px;padding:20px 34px;border-radius:60px}
.foto{background-size:cover;background-position:center;filter:contrast(1.05) saturate(1.06)}
.tela{background-size:100% auto;background-position:top center;background-repeat:no-repeat}
"""


# ---------------- layouts ----------------
def revista(p, f):
    """Capa de revista: foto em tela cheia, título enorme em serifa, faixa de fatos."""
    ft = f["foto"]
    return f"""<style>
.bg{{position:absolute;inset:0}}.vel{{position:absolute;inset:0;background:linear-gradient(180deg,rgba(0,0,0,.05) 30%,rgba(0,0,0,.78))}}
.topo{{position:absolute;top:54px;left:60px;right:60px;display:flex;justify-content:space-between;align-items:center;color:#fff}}
.ed{{font-family:var(--texto);font-size:24px;letter-spacing:4px;text-transform:uppercase;border:2px solid #fff;padding:10px 18px;border-radius:6px;background:rgba(0,0,0,.45)}}
.bg::after{{content:'';position:absolute;inset:0 0 auto;height:260px;background:linear-gradient(rgba(0,0,0,.45),transparent)}}
h1{{position:absolute;left:60px;right:60px;bottom:330px;font-family:var(--titulo);font-weight:700;font-size:104px;line-height:.98;color:#fff;letter-spacing:-2px}}
h1 i{{color:var(--a2);font-style:italic}}
.fatos{{position:absolute;left:60px;right:60px;bottom:150px;display:flex;gap:18px;flex-wrap:wrap}}
.fatos div{{background:rgba(255,255,255,.14);backdrop-filter:blur(6px);border:1px solid rgba(255,255,255,.4);color:#fff;font-size:26px;padding:12px 20px;border-radius:40px}}
.base{{position:absolute;left:60px;right:60px;bottom:48px;display:flex;justify-content:space-between;align-items:center;color:#fff;font-size:28px}}
.cred{{position:absolute;left:60px;bottom:14px}}
</style>
<div class="bg foto" style="background-image:url({ft['arquivo']});background-position:{p.get('foco','center')}"></div><div class=vel></div>
<div class=topo>{marca('#fff')}<div class=ed>{e(p['kicker'])}</div></div>{credito(ft)}
<h1>{p['titulo_html']}</h1>
<div class=fatos>{''.join(f'<div>{e(x)}</div>' for x in p['fatos'])}</div>
<div class=base><span>{e(p['apoio'])}</span><span class=cta>{e(p['cta'])}</span></div>"""


def mosaico(p, f):
    """Três fotos em grade assimétrica, cada uma com nome e família."""
    fs = f["fotos"]
    cel = lambda i, cls: (f'<div class="t {cls} foto" style="background-image:url({fs[i]["arquivo"]})">'
                          f'<div class=n><b>{e(p["nomes"][i][0])}</b><span>{e(p["nomes"][i][1])}</span></div>'
                          '</div>')
    return f"""<style>
.topo{{position:absolute;top:56px;left:60px;right:60px;display:flex;justify-content:space-between;align-items:flex-start}}
h1{{position:absolute;top:150px;left:60px;right:60px;font-family:var(--titulo);font-size:76px;line-height:1;letter-spacing:-1px}}
h1 em{{color:var(--a2);font-style:italic}}
.g{{position:absolute;top:350px;left:60px;right:60px;height:780px;display:grid;grid-template-columns:1.25fr 1fr;grid-template-rows:1fr 1fr;gap:18px}}
.t{{border-radius:26px;position:relative;overflow:hidden}}.a{{grid-row:1/3}}
.n{{position:absolute;left:18px;bottom:18px;background:var(--pap);border-radius:16px;padding:12px 18px;box-shadow:0 8px 24px rgba(0,0,0,.18)}}
.n b{{display:block;font-size:30px}}.n span{{font-size:21px;opacity:.75;font-style:italic}}
.fc{{position:absolute;left:60px;right:60px;top:1142px;font-size:16px;opacity:.75}}
.base{{position:absolute;left:60px;right:60px;bottom:52px;display:flex;justify-content:space-between;align-items:center;font-size:28px}}
.cta{{background:var(--ink);color:var(--bg)}}
</style>
<div class=topo>{marca()}<span style="font-size:26px;letter-spacing:3px;text-transform:uppercase;color:var(--a2)">{e(p['kicker'])}</span></div>
<h1>{p['titulo_html']}</h1>
<div class=g>{cel(0,'a')}{cel(1,'b')}{cel(2,'c')}</div>
<div class=fc>Fotos: {' · '.join(e(x['autor']) + ' (' + e(x['licenca']) + ')' for x in fs)}</div>
<div class=base><span style="max-width:520px">{e(p['apoio'])}</span><span class=cta>{e(p['cta'])}</span></div>"""


def tela_diagonal(p, f):
    """Campo de cor em diagonal, tela real do app como cartão inclinado e foto em círculo."""
    ft, tl = f["foto"], f["tela"]
    return f"""<style>
.diag{{position:absolute;inset:0;background:linear-gradient(118deg,var(--bg) 0 52%,var(--a1) 52% 100%)}}
.marcaw{{position:absolute;top:56px;left:60px}}
h1{{position:absolute;top:170px;left:60px;width:520px;font-family:var(--titulo);font-size:88px;line-height:.98;letter-spacing:-2px}}
h1 em{{color:var(--a1);font-style:normal}}
.sub{{position:absolute;top:520px;left:60px;width:470px;font-size:29px;line-height:1.35}}
.card{{position:absolute;right:70px;top:120px;width:420px;height:860px;border-radius:34px;transform:rotate(4deg);
box-shadow:0 40px 80px rgba(0,0,0,.35);border:10px solid #fff;background-color:#fff}}
.lbl{{position:absolute;right:90px;top:1000px;transform:rotate(4deg);background:var(--a2);color:var(--ink);font-weight:700;font-size:24px;padding:10px 18px;border-radius:10px}}
.circ{{position:absolute;left:60px;top:700px;width:400px;height:400px;border-radius:50%;border:12px solid var(--pap)}}
.cred{{position:absolute;left:70px;top:664px;color:var(--ink)}}
.base{{position:absolute;left:60px;right:60px;bottom:50px;display:flex;justify-content:space-between;align-items:center}}
.cta{{background:var(--ink);color:var(--pap);font-size:28px}}
</style><div class=diag></div><div class=marcaw>{marca()}</div>
<h1>{p['titulo_html']}</h1><div class=sub>{e(p['apoio'])}</div>
<div class="card tela" style="background-image:url({tl})"></div><div class=lbl>{e(p['rotulo_tela'])}</div>
<div class="circ foto" style="background-image:url({ft['arquivo']})"></div>{credito(ft,'var(--ink)',False)}
<div class=base><span></span><span class=cta>{e(p['cta'])}</span></div>"""


def polaroid(p, f):
    """Papel com foto instantânea inclinada, legenda manuscrita e selo de resposta."""
    ft = f["foto"]
    return f"""<style>
body{{background:radial-gradient(circle at 30% 20%,rgba(255,255,255,.35),transparent 60%),var(--bg)}}
.marcaw{{position:absolute;top:70px;left:70px}}
h1{{position:absolute;top:180px;left:70px;right:70px;font-family:var(--titulo);font-size:96px;line-height:1;letter-spacing:-1px}}
.pol{{position:absolute;top:430px;left:120px;width:840px;background:var(--pap);padding:34px 34px 130px;transform:rotate(-3deg);box-shadow:0 30px 60px rgba(0,0,0,.3)}}
.pol .im{{width:100%;height:700px}}
.pol .mao{{position:absolute;left:40px;right:40px;bottom:36px;font-family:var(--mao);font-size:64px;color:var(--a1);text-align:center}}
.fita{{position:absolute;top:400px;left:430px;width:220px;height:60px;background:rgba(255,255,255,.55);transform:rotate(-6deg)}}
.cred{{position:absolute;left:130px;top:1350px;color:var(--ink)}}
.resp{{position:absolute;left:70px;right:70px;top:1410px;background:var(--a2);color:var(--pap);border-radius:28px;padding:34px 40px;font-size:36px;line-height:1.3}}
.resp b{{font-family:var(--mao);font-size:52px;color:var(--pap);display:block}}
.cta{{position:absolute;left:70px;bottom:80px;background:var(--a1);color:var(--pap)}}
</style><div class=marcaw>{marca()}</div><h1>{e(p['titulo'])}</h1>
<div class=pol><div class="im foto" style="background-image:url({ft['arquivo']})"></div><div class=mao>{e(p['legenda_mao'])}</div></div>
<div class=fita></div>{credito(ft,'var(--ink)',False)}
<div class=resp><b>{e(p['resposta_titulo'])}</b>{e(p['resposta'])}</div><span class=cta>{e(p['cta'])}</span>"""


def ficha_zoom(p, f):
    """Editorial branco: recorte ampliado de uma tela real com marcações de destaque."""
    tl = f["tela"]
    notas = "".join(f'<div class=nota style="top:{y}px"><span>{i+1}</span>{e(t)}</div>' for i, (y, t) in enumerate(p["notas"]))
    return f"""<style>
.marcaw{{position:absolute;top:70px;left:70px}}
.k{{position:absolute;top:80px;right:70px;font-family:var(--texto);font-size:24px;letter-spacing:3px;color:var(--a1);text-transform:uppercase}}
h1{{position:absolute;top:180px;left:70px;right:70px;font-family:var(--titulo);font-size:84px;line-height:1;letter-spacing:-1px}}
h1 em{{color:var(--a1);font-style:italic}}
.z{{position:absolute;top:440px;left:70px;width:700px;height:1200px;border-radius:24px;border:3px solid var(--ink);background-color:#fff;overflow:hidden}}
.z::after{{content:'';position:absolute;left:0;right:0;bottom:0;height:240px;background:linear-gradient(rgba(255,255,255,0),#fff)}}
.nota{{position:absolute;left:800px;width:220px;font-size:27px;line-height:1.28}}
.nota span{{display:grid;place-items:center;width:52px;height:52px;border-radius:50%;background:var(--a1);color:#fff;font-weight:700;margin-bottom:10px}}
.rod{{position:absolute;left:70px;right:70px;top:1664px;font-size:26px;line-height:1.35;border-top:3px solid var(--ink);padding-top:16px}}
.cta{{position:absolute;left:70px;bottom:44px;background:var(--a1);color:#fff;font-size:30px;padding:16px 30px}}
</style><div class=marcaw>{marca()}</div><div class=k>{e(p['kicker'])}</div><h1>{p['titulo_html']}</h1>
<div class="z tela" style="background-image:url({tl})"></div>{notas}
<div class=rod>{e(p['apoio'])}</div><span class=cta>{e(p['cta'])}</span>"""


def tipografico(p, f):
    """Só tipografia em blocos de cor, sem foto: a mensagem central em três linhas."""
    linhas = "".join(f'<div class="l l{i}">{e(t)}</div>' for i, t in enumerate(p["linhas"]))
    ft = f.get("foto")
    visor = (f'<div class="visor foto" style="background-image:url({ft["arquivo"]});background-position:{p.get("foco","center")}">'
             '<i class=c1></i><i class=c2></i><i class=c3></i><i class=c4></i>'
             f'<span class=tag>{e(p.get("rotulo_visor",""))}</span></div>'
             f'<span class="cred vcred" style="color:var(--ink)">Foto: {e(ft["autor"])} · {e(ft["licenca"])}</span>') if ft else ""
    return f"""<style>
.marcaw{{position:absolute;top:70px;left:70px}}
.ls{{position:absolute;top:180px;left:70px;right:70px}}
.l{{font-family:var(--titulo);font-weight:800;font-size:128px;line-height:.92;letter-spacing:-4px;margin-bottom:18px}}
.visor{{position:absolute;top:720px;left:70px;right:70px;height:700px;border-radius:8px}}
.visor i{{position:absolute;width:90px;height:90px;border:8px solid var(--ink)}}
.visor .c1{{top:-18px;left:-18px;border-right:0;border-bottom:0}}.visor .c2{{top:-18px;right:-18px;border-left:0;border-bottom:0}}
.visor .c3{{bottom:-18px;left:-18px;border-right:0;border-top:0}}.visor .c4{{bottom:-18px;right:-18px;border-left:0;border-top:0}}
.visor .tag{{position:absolute;left:24px;bottom:24px;background:var(--ink);color:var(--bg);font-family:var(--texto);font-weight:700;font-size:26px;padding:10px 18px;border-radius:8px}}
.vcred{{position:absolute;right:70px;top:1440px;font-size:17px}}
.l1{{background:var(--ink);color:var(--bg);display:inline-block;padding:6px 24px 16px;transform:rotate(-2deg)}}
.l2{{color:transparent;-webkit-text-stroke:4px var(--ink)}}
.sub{{position:absolute;left:70px;right:70px;top:1500px;font-size:42px;line-height:1.3;font-weight:700}}
.cta{{position:absolute;left:70px;bottom:90px;background:var(--ink);color:var(--bg);font-size:36px}}
.rodape{{position:absolute;left:70px;right:70px;bottom:40px;font-size:20px}}
</style><div class=marcaw>{marca()}</div><div class=ls>{linhas}</div>
{visor}
<div class=sub>{e(p['apoio'])}</div><span class=cta>{e(p['cta'])}</span>"""


def passos_tela(p, f):
    """Tela inicial real do app num quadro limpo (sem corpo de celular) e passos numerados em coluna."""
    tl = f["tela"]
    passos = "".join(f'<div class=ps><b>{i+1}</b><div><h3>{e(a)}</h3><p>{e(b)}</p></div></div>' for i, (a, b) in enumerate(p["passos"]))
    return f"""<style>
.marcaw{{position:absolute;top:70px;left:70px}}
h1{{position:absolute;top:160px;left:70px;right:70px;font-family:var(--titulo);font-size:104px;line-height:.96;letter-spacing:-2px;color:var(--ink)}}
h1 em{{color:var(--a1);font-style:normal}}
.q{{position:absolute;top:440px;right:70px;width:520px;height:1180px;border-radius:40px;border:8px solid var(--a1);background-color:#fff}}
.col{{position:absolute;top:520px;left:70px;width:400px}}
.ps{{display:flex;gap:20px;margin-bottom:80px;color:var(--ink)}}
.ps b{{flex:none;display:grid;place-items:center;width:72px;height:72px;border-radius:20px;background:var(--a1);color:var(--bg);font-size:38px}}
.ps h3{{font-family:var(--titulo);font-size:44px;line-height:1.05;margin-bottom:8px}}.ps p{{font-size:29px;line-height:1.3;opacity:.85}}
.cta{{position:absolute;left:70px;bottom:120px;background:var(--a1);color:var(--bg)}}
.nota{{position:absolute;left:70px;bottom:60px;font-size:20px;color:var(--ink);opacity:.7}}
</style><div class=marcaw>{marca()}</div><h1>{p['titulo_html']}</h1>
<div class=col>{passos}</div><div class="q tela" style="background-image:url({tl})"></div>
<span class=cta>{e(p['cta'])}</span><div class=nota>{e(p.get('nota',''))}</div>"""


def enquete(p, f):
    """Foto em arco, duas opções de enquete e a resposta verificada logo abaixo."""
    ft = f["foto"]
    ops = "".join(f'<div class="op{" ok" if i == p["certa"] else ""}">{e(t)}</div>' for i, t in enumerate(p["opcoes"]))
    return f"""<style>
.marcaw{{position:absolute;top:70px;left:70px}}
.arco{{position:absolute;top:170px;left:90px;right:90px;height:900px;border-radius:450px 450px 40px 40px;border:10px solid var(--pap)}}
.cred{{position:absolute;right:90px;top:1080px}}
h1{{position:absolute;top:1130px;left:70px;right:70px;text-align:center;font-family:var(--titulo);font-size:84px;line-height:1;letter-spacing:-1px}}
.ops{{position:absolute;top:1330px;left:70px;right:70px;display:grid;grid-template-columns:1fr 1fr;gap:24px}}
.op{{background:var(--pap);border:4px solid var(--ink);border-radius:30px;text-align:center;font-size:44px;font-weight:700;padding:28px}}
.op.ok{{background:var(--a1);color:#fff;border-color:var(--a1)}}
.r{{position:absolute;top:1500px;left:70px;right:70px;text-align:center;font-size:32px;line-height:1.3}}
.cta{{position:absolute;left:50%;transform:translateX(-50%);bottom:90px;background:var(--ink);color:var(--bg);white-space:nowrap}}
</style><div class=marcaw>{marca()}</div>
<div class="arco foto" style="background-image:url({ft['arquivo']});background-position:{p.get('foco','center')}"></div>{credito(ft,'var(--ink)',False)}
<h1>{e(p['titulo'])}</h1><div class=ops>{ops}</div><div class=r>{e(p['resposta'])}</div><span class=cta>{e(p['cta'])}</span>"""


# --- cenas de Reels (1080×1920) ---
def cena_gancho(p, f):
    ft = f.get("foto")
    fundo = f'<div class="foto" style="position:absolute;inset:0;background-image:url({ft["arquivo"]})"></div><div class=v></div>' if ft else ""
    cor = "#fff" if ft else "var(--ink)"
    realce = ("h1{text-shadow:0 3px 18px rgba(0,0,0,.45)}h1 em{color:#fff;background:var(--a1);padding:0 14px;"
              "-webkit-box-decoration-break:clone;box-decoration-break:clone;text-shadow:none}") if ft else ""
    return f"""<style>.v{{position:absolute;inset:0;background:linear-gradient(0deg,rgba(0,0,0,.75),rgba(0,0,0,.05) 60%)}}
h1{{position:absolute;left:70px;right:70px;bottom:{420 if ft else 760}px;font-family:var(--titulo);font-size:{110 if ft else 100}px;line-height:.98;color:{cor};letter-spacing:-2px}}
h1 em{{color:var(--a1);font-style:normal}}{realce}.marcaw{{position:absolute;top:80px;left:70px}}.cred{{position:absolute;left:70px;bottom:120px}}
.tag{{position:absolute;left:70px;bottom:300px;background:var(--a1);color:var(--bg);font-weight:700;font-size:34px;padding:14px 26px;border-radius:14px}}
</style>{fundo}<div class=marcaw>{marca(cor)}</div><h1>{p['titulo_html']}</h1>
{f'<div class=tag>{e(p["tag"])}</div>' if p.get('tag') else ''}{credito(ft)}"""


def cena_tela(p, f):
    tl = f["tela"]
    return f"""<style>.marcaw{{position:absolute;top:80px;left:70px}}
h2{{position:absolute;top:190px;left:70px;right:70px;font-family:var(--titulo);font-size:76px;line-height:1.02;letter-spacing:-1px}}
h2 em{{color:var(--a1);font-style:normal}}
.t{{position:absolute;top:470px;left:150px;right:150px;height:1300px;border-radius:44px;border:10px solid var(--ink);background-color:#fff;box-shadow:0 30px 70px rgba(0,0,0,.25)}}
.sel{{position:absolute;left:110px;right:110px;border:6px solid var(--a1);border-radius:26px}}
</style><div class=marcaw>{marca()}</div><h2>{p['titulo_html']}</h2><div class="t tela" style="background-image:url({tl})"></div>
{f'<div class=sel style="top:{p["destaque"][0]}px;height:{p["destaque"][1]}px"></div>' if p.get('destaque') else ''}"""


def cena_final(p, f):
    return f"""<style>body{{display:grid;place-items:center;text-align:center}}
.w{{padding:0 90px}}.w img{{width:240px;height:240px}}
h2{{font-family:var(--titulo);font-size:112px;line-height:1;margin:44px 0 34px;letter-spacing:-2px}}
p{{font-size:44px;line-height:1.3;margin-bottom:64px}}.cta{{font-size:46px;padding:26px 46px}}
</style><div class=w><img src="assets/simbolo.png"><h2>{e(p['titulo'])}</h2><p>{e(p['apoio'])}</p><span class=cta>{e(p['cta'])}</span></div>"""


LAYOUTS = {"revista": revista, "mosaico": mosaico, "tela_diagonal": tela_diagonal, "polaroid": polaroid,
           "ficha_zoom": ficha_zoom, "tipografico": tipografico, "passos_tela": passos_tela, "enquete": enquete,
           "cena_gancho": cena_gancho, "cena_tela": cena_tela, "cena_final": cena_final}
FORMATOS = {"feed": (1080, 1350), "story": (1080, 1920), "reel": (1080, 1920)}
