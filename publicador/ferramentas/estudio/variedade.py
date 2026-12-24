#!/usr/bin/env python3
"""Controle de variedade: barra lotes repetitivos antes de qualquer aprovação.

    python3 variedade.py SAIDA [--historico publicador/fila] [--prancha prancha.jpg]

Regras (código de saída 1 se alguma falhar):
1. No lote, nenhuma peça repete paleta, par de fontes ou foto de outra peça.
2. No lote, nenhum layout de peça estática aparece em mais de uma peça (Reels usam as cenas próprias, mas não repetem
   a paleta nem as fontes de outra peça).
3. Semelhança visual (hash de diferença 16×16 + histograma de cor) entre duas peças do lote abaixo do limite.
4. Nenhuma peça parecida demais com uma arte já publicada no histórico (fila/), para não voltar ao molde antigo.
"""
import argparse, json, sys
from itertools import combinations
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

LIM_HASH = 0.80   # semelhança máxima aceita (1 = idêntica)
LIM_HIST = 0.85


def imagem(d):
    for n in ("arte.jpg", "story.jpg", "capa.jpg"):
        if (d / n).exists():
            return d / n


def dhash(p, n=16):
    im = Image.open(p).convert("L").resize((n + 1, n))
    px = list(im.tobytes())
    return [px[r * (n + 1) + c] > px[r * (n + 1) + c + 1] for r in range(n) for c in range(n)]


def hist(p):
    im = Image.open(p).convert("RGB").resize((96, 96)).quantize(64, method=Image.Quantize.MEDIANCUT).convert("RGB")
    h = [0] * 64
    b_ = im.tobytes()
    for r, g, b in zip(b_[0::3], b_[1::3], b_[2::3]):
        h[(r // 64) * 16 + (g // 64) * 4 + b // 64] += 1
    s = sum(h)
    return [x / s for x in h]


sim_hash = lambda a, b: sum(x == y for x, y in zip(a, b)) / len(a)
sim_hist = lambda a, b: sum(min(x, y) for x, y in zip(a, b))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("saida"); ap.add_argument("--historico"); ap.add_argument("--prancha")
    a = ap.parse_args()
    pecas = []
    for d in sorted(p for p in Path(a.saida).iterdir() if (p / "peca.json").exists()):
        m = json.loads((d / "peca.json").read_text()); img = imagem(d)
        pecas.append({"d": d, "m": m, "img": img, "h": dhash(img), "c": hist(img)})
    if len(pecas) < 2:
        sys.exit(f"nenhum lote para comparar em {a.saida} ({len(pecas)} peça)")
    falhas = []
    for campo in ("paleta", "fontes"):
        vistos = {}
        for p in pecas:
            v = p["m"][campo]
            if v in vistos:
                falhas.append(f"{campo} '{v}' repetida em {vistos[v]} e {p['m']['id']}")
            vistos[v] = p["m"]["id"]
    fotos = {}
    for p in pecas:
        for f in p["m"]["fotos"]:
            if f in fotos:
                falhas.append(f"foto '{f}' repetida em {fotos[f]} e {p['m']['id']}")
            fotos[f] = p["m"]["id"]
    lays = {}
    for p in pecas:
        if p["m"]["formato"] != "reel":
            l = p["m"]["layout"]
            if l in lays:
                falhas.append(f"layout '{l}' repetido em {lays[l]} e {p['m']['id']}")
            lays[l] = p["m"]["id"]
    pior = (0, "")
    for x, y in combinations(pecas, 2):
        sh, sc = sim_hash(x["h"], y["h"]), sim_hist(x["c"], y["c"])
        if sh > pior[0]:
            pior = (sh, f"{x['m']['id']} × {y['m']['id']}")
        if sh > LIM_HASH and sc > LIM_HIST:
            falhas.append(f"{x['m']['id']} e {y['m']['id']} parecidas demais (estrutura {sh:.2f}, cor {sc:.2f})")
    hist_pior = (0, "")
    if a.historico:
        antigas = [p for p in Path(a.historico).glob("*/*/*") if p.name in ("arte.jpg", "story.jpg", "capa.jpg")]
        hh = [(p, dhash(p), hist(p)) for p in antigas]
        for p in pecas:
            for q, h2, c2 in hh:
                sh, sc = sim_hash(p["h"], h2), sim_hist(p["c"], c2)
                if sh > hist_pior[0]:
                    hist_pior = (sh, f"{p['m']['id']} × {q.parent.parent.name}/{q.parent.name}")
                if sh > LIM_HASH and sc > LIM_HIST:
                    falhas.append(f"{p['m']['id']} parecida demais com a publicação antiga {q.parent.name}")
        print(f"histórico comparado: {len(hh)} artes publicadas")
    print(f"maior semelhança estrutural no lote: {pior[0]:.2f} ({pior[1]})")
    if a.historico:
        print(f"maior semelhança com o histórico: {hist_pior[0]:.2f} ({hist_pior[1]})")
    if a.prancha:
        prancha(pecas, Path(a.prancha))
    for f in falhas:
        print("REPETIÇÃO:", f)
    print("OK: lote variado" if not falhas else f"{len(falhas)} problema(s)")
    sys.exit(1 if falhas else 0)


def prancha(pecas, saida):
    W, H, cols = 540, 960, 5
    linhas = (len(pecas) + cols - 1) // cols
    fundo = Image.new("RGB", (cols * W + 40, linhas * (H + 120) + 40), "#F2F2F2"); dr = ImageDraw.Draw(fundo)
    try:
        f1 = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 30)
        f2 = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 20)
    except OSError:
        f1 = f2 = ImageFont.load_default()
    for i, p in enumerate(pecas):
        im = Image.open(p["img"]).convert("RGB"); im.thumbnail((W - 30, H - 20))
        x, y = 20 + (i % cols) * W, 20 + (i // cols) * (H + 120)
        fundo.paste(im, (x + (W - 30 - im.width) // 2, y))
        m = p["m"]
        dr.text((x, y + H), f"{i+1}. {m['formato'].upper()}", fill="#111", font=f1)
        dr.text((x, y + H + 38), f"{m['layout']}"[:44], fill="#444", font=f2)
        dr.text((x, y + H + 62), f"{m['paleta']} · {m['fontes']}"[:44], fill="#444", font=f2)
        dr.text((x, y + H + 86), f"CTA: {m['cta']}"[:44], fill="#444", font=f2)
    fundo.save(saida, quality=88)
    print("prancha:", saida)


if __name__ == "__main__":
    main()
