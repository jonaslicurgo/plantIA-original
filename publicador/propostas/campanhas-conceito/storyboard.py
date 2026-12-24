#!/usr/bin/env python3
"""Gera o documento de avaliação (HTML + PDF) com auditoria, conceitos, roteiros e storyboards das campanhas."""
import json, re, subprocess, sys
from html import escape as E
from pathlib import Path

AQUI = Path(__file__).resolve().parent
TRACO = 'fill="none" stroke="#3b3b3b" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"'
CLARO = 'fill="none" stroke="#9a9a9a" stroke-width="1.6" stroke-linecap="round"'

ESBOCO = {
    "macro": f'''<path {TRACO} d="M20 300 C 80 120, 220 60, 300 40 C 260 160, 180 280, 20 300 Z"/>
      <path {CLARO} d="M30 292 C 120 220, 210 130, 296 44"/><path {CLARO} d="M90 245 l-30 -40 M140 200 l-40 -50 M190 150 l-35 -55 M120 222 l45 15 M175 170 l50 10 M225 115 l45 5"/>
      <ellipse {TRACO} cx="205" cy="200" rx="16" ry="20"/><path {CLARO} d="M199 192 q4 -6 9 -2"/>''',
    "close": f'''<path {TRACO} d="M95 330 L105 250 H215 L225 330 Z"/><path {TRACO} d="M100 250 H220"/>
      <path {TRACO} d="M160 250 C 150 190, 120 150, 70 130 C 110 120, 150 150, 160 200"/>
      <path {TRACO} d="M160 250 C 175 170, 220 120, 270 110 C 245 150, 200 180, 165 220"/>
      <path {TRACO} d="M160 245 C 160 170, 165 110, 160 60 C 185 100, 180 170, 163 230"/>''',
    "medio": f'''<circle {TRACO} cx="160" cy="105" r="38"/><path {TRACO} d="M70 340 C 75 230, 110 175, 160 172 C 210 175, 245 230, 250 340"/>
      <rect {TRACO} x="185" y="205" width="40" height="70" rx="6" transform="rotate(-12 205 240)"/><path {TRACO} d="M150 270 C 170 260, 185 245, 192 238"/>
      <path {CLARO} d="M30 330 C 40 280, 55 250, 50 210 M50 300 C 30 290, 20 270, 25 250 M50 280 c 15 -15 25 -15 35 -12"/>''',
    "aberto": f'''<path {CLARO} d="M0 240 H320"/><path {TRACO} d="M30 240 V170 L80 130 L130 170 V240"/><path {CLARO} d="M65 240 v-35 h30 v35"/>
      <path {TRACO} d="M210 240 C 205 200, 215 170, 240 150 C 265 170, 275 200, 270 240 Z"/><path {TRACO} d="M240 240 V275"/>
      <circle {TRACO} cx="170" cy="222" r="7"/><path {TRACO} d="M170 229 V255 M170 240 l-9 9 M170 240 l9 9 M170 255 l-7 15 M170 255 l7 15"/>
      <circle {CLARO} cx="270" cy="60" r="20"/><path {CLARO} d="M0 300 C 80 285, 240 285, 320 300"/>''',
    "pov-celular": f'''<rect {TRACO} x="95" y="60" width="130" height="240" rx="18"/><rect {CLARO} x="105" y="80" width="110" height="185" rx="6"/>
      <path {TRACO} d="M150 230 C 140 190, 125 170, 112 165 M150 230 C 160 180, 185 160, 205 158 M150 232 C 150 190, 150 150, 152 120"/>
      <path {TRACO} d="M118 96 h14 M118 96 v14 M202 96 h-14 M202 96 v14 M118 250 h14 M118 250 v-14 M202 250 h-14 M202 250 v-14"/>
      <circle {TRACO} cx="160" cy="282" r="9"/><path {TRACO} d="M60 330 C 70 290, 90 270, 100 250 M265 330 C 255 300, 240 280, 226 262"/>''',
    "tela-app": f'''<rect {TRACO} x="80" y="30" width="160" height="300" rx="22"/><rect {CLARO} x="95" y="55" width="130" height="18" rx="4"/>
      <rect {TRACO} x="95" y="85" width="130" height="95" rx="8"/><path {CLARO} d="M105 165 l25 -30 l20 20 l15 -15 l30 25"/>
      <path {TRACO} d="M95 196 h90"/><path {CLARO} d="M95 212 h120 M95 226 h110 M95 240 h120 M95 254 h80"/>
      <rect {CLARO} x="95" y="272" width="60" height="20" rx="10"/><rect {CLARO} x="165" y="272" width="60" height="20" rx="10"/>''',
    "maos": f'''<path {TRACO} d="M40 330 C 60 260, 90 230, 120 222 C 140 218, 150 230, 140 245 C 130 255, 115 262, 110 275"/>
      <path {TRACO} d="M280 330 C 262 262, 232 232, 200 222 C 180 218, 170 230, 180 245 C 190 255, 205 262, 210 275"/>
      <path {TRACO} d="M120 240 C 140 255, 180 255, 200 240"/><path {TRACO} d="M160 245 C 155 200, 140 170, 115 150 C 150 150, 165 180, 162 215 M160 240 C 170 195, 190 170, 215 160 C 205 190, 185 210, 165 228"/>
      <path {CLARO} d="M125 250 q35 12 70 0"/>''',
}


def setas(mov):
    m = (mov or "").lower(); s = []
    if re.search(r"whip|chicote|giro rápido", m):
        s.append(f'<path {CLARO} d="M40 40 h70 M40 52 h55 M40 64 h70"/><path {TRACO} d="M120 52 h60 l-12 -10 M180 52 l-12 10"/>')
    elif re.search(r"panor|pan |pan$|travelling|lateral|desliza|acompanha", m):
        s.append(f'<path {TRACO} stroke="#c2410c" d="M70 30 H250 l-14 -10 M250 30 l-14 10"/>')
    if re.search(r"aproxim|push|zoom in|dolly in|avança|entra", m):
        s.append(f'<path {TRACO} stroke="#c2410c" d="M25 25 l30 30 l0 -14 M55 55 l-14 0 M295 25 l-30 30 l0 -14 M265 55 l14 0 M25 335 l30 -30 l0 14 M55 305 l-14 0 M295 335 l-30 -30 l0 14 M265 305 l14 0"/>')
    if re.search(r"afast|pull|zoom out|recua|abre", m):
        s.append(f'<path {TRACO} stroke="#c2410c" d="M55 55 l-30 -30 l14 0 M25 25 l0 14 M265 55 l30 -30 l-14 0 M295 25 l0 14"/>')
    if re.search(r"tilt|sobe|desce|vertical|grua|drone", m):
        s.append(f'<path {TRACO} stroke="#c2410c" d="M300 80 V280 l-10 -14 M300 280 l10 -14"/>')
    return "".join(s)


def painel(p):
    enq = p.get("enquadramento", "close").split("|")[0].strip().lower()
    chave = next((k for k in ESBOCO if k in enq), "close")
    if chave == "maos" and "celular" in (p.get("desenho", "") + p.get("acao", "")).lower():
        chave = "pov-celular"
    txt = (p.get("texto_tela") or "").strip()
    chip = f'<div class=chip>“{E(txt)}”</div>' if txt and not txt.startswith("(") else ""
    return f"""<div class=painel><div class=quadro><svg viewBox="0 0 320 360">{ESBOCO[chave]}{setas(p.get('movimento'))}</svg>{chip}
 <span class=num>{p['n']}</span><span class=tempo>{p['inicio_s']:.1f}–{p['fim_s']:.1f}s</span><span class=enq>{E(enq)}</span></div>
 <p class=des>{E(p.get('desenho',''))}</p>
 <dl><dt>Ação</dt><dd>{E(p.get('acao',''))}</dd><dt>Câmera</dt><dd>{E(p.get('movimento',''))}</dd><dt>Luz</dt><dd>{E(p.get('luz',''))}</dd>
 <dt>Som</dt><dd>{E(p.get('som',''))}</dd><dt>Transição</dt><dd>{E(p.get('transicao',''))}</dd></dl></div>"""


def lista(v):
    if isinstance(v, list):
        return "<ul>" + "".join(f"<li>{E(str(x))}</li>" for x in v) + "</ul>"
    if isinstance(v, dict):
        return "<dl class=kv>" + "".join(f"<dt>{E(k.replace('_', ' '))}</dt><dd>{lista(x)}</dd>" for k, x in v.items()) + "</dl>"
    return E(str(v))


def campanha(c, cor):
    planos = c["filme_30s"]["planos"]
    return f"""<section class=camp style="--c:{cor}">
<div class=capa><p class=rot>Campanha {E(c['campanha'])}</p><h2>{E(c['nome'])}</h2><p class=linha>{E(c.get('linha',''))}</p></div>
<div class=grade2><div><h3>Ideia central</h3><p>{E(c['ideia_central'])}</p><h3>Insight</h3><p>{E(c['insight'])}</p>
<h3>Tom</h3><p>{E(c['tom'])}</p><h3>Público</h3><p>{E(c['publico'])}</p>{('<h3>Personagens</h3>' + lista(c['personagens'])) if c.get('personagens') else ''}</div>
<div><h3>Por que não é slide</h3><p>{E(c.get('por_que_nao_e_slide',''))}</p><h3>Música e som</h3>{lista(c['musica_e_som'])}</div></div>
<h3 class=sb>Storyboard — filme de 30 s ({len(planos)} planos)</h3><div class=paineis>{''.join(painel(p) for p in planos)}</div>
<div class=grade2><div><h3>Versão de 15 s</h3><p>{E(c.get('versao_15s',''))}</p><h3>Ganchos alternativos</h3>{lista(c.get('ganchos_alternativos', []))}
<h3>Legenda do Instagram</h3><p class=leg>{E(c.get('legenda_instagram',''))}</p></div>
<div><h3>Produção</h3>{lista(c.get('producao', {}))}<h3>Conformidade</h3><p>{lista(c.get('conformidade',''))}</p></div></div></section>"""


def main():
    a = json.loads((AQUI / "campanha-a.json").read_text()); b = json.loads((AQUI / "campanha-b.json").read_text())
    auditoria = (AQUI / "auditoria.html").read_text()
    h = f"""<!doctype html><html lang=pt-BR><meta charset=utf-8><title>PLANET-IA — Duas propostas de campanha</title><style>
@page{{size:A4;margin:14mm}}body{{font:13px/1.5 system-ui,-apple-system,Segoe UI,sans-serif;color:#1d1d1b;margin:0;background:#fff}}
.topo{{padding:28px 0 8px;border-bottom:3px solid #1d1d1b}}.topo h1{{font-size:30px;margin:0}}.topo p{{margin:4px 0;color:#555}}
h2{{font-size:34px;margin:4px 0}}h3{{font-size:14px;text-transform:uppercase;letter-spacing:.06em;color:var(--c,#1d1d1b);margin:16px 0 4px}}
.camp{{break-before:page}}.capa{{background:var(--c);color:#fff;padding:26px 28px;border-radius:14px}}.capa .rot{{margin:0;opacity:.85;font-weight:600}}
.linha{{font-size:18px;margin:6px 0 0;font-style:italic}}.grade2{{display:grid;grid-template-columns:1fr 1fr;gap:28px}}
.paineis{{display:grid;grid-template-columns:repeat(3,1fr);gap:14px}}.painel{{break-inside:avoid;border:1px solid #ddd;border-radius:10px;padding:8px;background:#fcfbf8}}
.quadro{{position:relative;aspect-ratio:9/16;max-height:250px;margin:0 auto;border:2px solid #1d1d1b;border-radius:6px;background:#fff;overflow:hidden}}
.quadro svg{{position:absolute;inset:8% 4%;width:92%;height:84%}}.num{{position:absolute;top:4px;left:6px;font-weight:800;font-size:18px}}
.tempo{{position:absolute;top:6px;right:6px;font-size:11px;background:#1d1d1b;color:#fff;padding:1px 6px;border-radius:8px}}
.enq{{position:absolute;bottom:4px;left:6px;font-size:10px;text-transform:uppercase;color:#777}}
.chip{{position:absolute;left:8%;right:8%;bottom:9%;text-align:center;font-weight:800;font-size:13px;background:var(--c);color:#fff;padding:4px 6px;border-radius:6px}}
.des{{font-weight:600;margin:6px 0 4px;font-size:12px}}dl{{margin:0;font-size:11px}}dt{{font-weight:700;color:#666;float:left;width:62px;clear:left}}dd{{margin:0 0 3px 64px}}
.kv dt{{width:auto;float:none;text-transform:capitalize;margin-top:6px}}.kv dd{{margin:0}}ul{{margin:4px 0;padding-left:18px}}.leg{{white-space:pre-wrap;background:#f4f1ea;padding:10px;border-radius:8px}}
.aviso{{background:#fff4e5;border-left:4px solid #c2410c;padding:10px 14px;margin:14px 0}}table{{border-collapse:collapse;width:100%;font-size:12px}}td,th{{border:1px solid #ddd;padding:5px 7px;text-align:left;vertical-align:top}}
</style><body><div class=topo><h1>PLANET-IA — Reestruturação do marketing e duas propostas de campanha</h1>
<p>Somente conceitos, roteiros e storyboards, para avaliação do proprietário. Nenhum vídeo foi produzido nesta etapa.</p></div>
{auditoria}{campanha(a, '#c2410c')}{campanha(b, '#2f5d50')}</body></html>"""
    (AQUI / "propostas.html").write_text(h)
    js = AQUI / "_pdf.js"
    js.write_text("""const {chromium}=require('playwright');(async()=>{const b=await chromium.launch();const p=await b.newPage();
await p.goto('file://'+process.argv[2]);await p.pdf({path:process.argv[3],format:'A4',printBackground:true,margin:{top:'14mm',bottom:'14mm',left:'12mm',right:'12mm'}});
await p.setViewportSize({width:1200,height:900});await p.screenshot({path:process.argv[4],fullPage:true});await b.close()})();""")
    subprocess.run(["node", str(js), str(AQUI / "propostas.html"), str(AQUI / "PLANET-IA-propostas-campanhas.pdf"), str(AQUI / "previa.png")], check=True)
    js.unlink(); print("ok")


if __name__ == "__main__":
    main()
