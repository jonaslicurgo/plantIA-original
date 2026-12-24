#!/usr/bin/env python3
"""Estúdio PLANET-IA: monta Feed, Stories e Reels com composições variadas (substitui o molde único de gerar.py).

    python3 estudio.py LOTE.json SAIDA --repo /caminho/plantIA-original --telas PASTA_TELAS --fontes PASTA_FONTSOURCE

- LOTE.json: lista de peças; cada peça escolhe layout, paleta e par de fontes de identidade.py.
- Fotos: só do banco botânico do app (plantia/static/botany). Autor e licença vêm de plantia/data/botanical_catalog.json,
  então o crédito sai sempre certo. Nenhuma imagem de terceiros fora do banco.
- Telas: capturas reais do app (captura_telas.js), recortadas por coordenadas declaradas no lote.
- Fontes: pacotes @fontsource (OFL-1.1) instalados com `npm i` (ver LEIA-ME.md).
- Saída: SAIDA/<id>/ com arte.jpg (ou story.jpg / reel.mp4 + capa.jpg + quadros/) e peca.json com "aprovada": false.
Nada é publicado nem colocado na fila: copiar para fila/ continua sendo um passo manual, depois da aprovação.
"""
import argparse, json, shutil, subprocess, sys
from pathlib import Path
from PIL import Image

AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI))
import identidade as ID  # noqa: E402


def catalogo(repo):
    itens = json.loads((repo / "plantia/data/botanical_catalog.json").read_text())
    return {i["id"]: i for i in itens}


EXTERNAS = json.loads((AQUI / "fotos/fotos.json").read_text()) if (AQUI / "fotos/fotos.json").exists() else {}


def foto(cat, repo, dest, sid):
    """Foto da espécie: primeiro o registro de fotos em alta resolução (fotos/fotos.json, com licença e fonte),
    senão a foto do banco botânico do app."""
    it = cat[sid]
    if sid in EXTERNAS:
        x = EXTERNAS[sid]; nome = f"assets/{sid}.jpg"
        shutil.copy(AQUI / x["arquivo"], dest / nome)
        return {"arquivo": nome, "autor": x["autor"], "licenca": x["licenca"], "fonte": x["fonte"],
                "especie": sid, "nome": it["labels"].get("pt"), "familia": it.get("family")}
    ph = it.get("photo") or {}
    if not ph.get("url") or not ph.get("license"):
        raise SystemExit(f"{sid}: espécie sem foto licenciada no banco botânico")
    src = repo / "plantia" / ph["url"].lstrip("/")
    nome = f"assets/{sid}{src.suffix}"
    shutil.copy(src, dest / nome)
    return {"arquivo": nome, "autor": ph.get("author", ""), "licenca": ph["license"], "fonte": ph.get("source", ""),
            "especie": sid, "nome": it["labels"].get("pt"), "familia": it.get("family")}


def tela(telas, dest, spec, n):
    im = Image.open(telas / spec["arquivo"]).convert("RGB")
    if spec.get("recorte"):
        im = im.crop(tuple(spec["recorte"]))
    nome = f"assets/tela-{n}.png"
    im.save(dest / nome)
    return nome


def html(peca, w, h, corpo):
    return (f"<!doctype html><html lang=pt-BR><head><meta charset=utf-8><style>{ID.css_fontes(peca['fontes'])}\n"
            f"{ID.css_paleta(peca['paleta'])}\n{ID.BASE.replace('{W}', str(w)).replace('{H}', str(h))}</style></head><body>{corpo}</body></html>")


def preparar(cat, args, dest, cena, n):
    """Resolve fotos e telas de uma peça ou cena; devolve o dicionário de mídias para o layout."""
    m = {}
    if cena.get("foto"):
        m["foto"] = foto(cat, args.repo, dest, cena["foto"])
    if cena.get("fotos"):
        m["fotos"] = [foto(cat, args.repo, dest, s) for s in cena["fotos"]]
    if cena.get("tela"):
        m["tela"] = tela(args.telas, dest, cena["tela"], n)
    return m


def renderizar(trabalhos):
    """trabalhos: [(arquivo_html, png, w, h)] numa única execução do navegador."""
    js = AQUI / "render.js"
    subprocess.run(["node", str(js), json.dumps([[str(a), str(b), w, h] for a, b, w, h in trabalhos])], check=True)


def montar_reel(quadros, duracoes, saida):
    """Cada quadro vira um plano com leve aproximação; transições cruzadas de 0,4 s; H.264 9:16, 30 qps."""
    ent, filtros, t = [], [], 0.0
    for i, (q, d) in enumerate(zip(quadros, duracoes)):
        ent += ["-i", str(q)]  # uma imagem; o zoompan gera os quadros do plano
        z = 1.0 + 0.04 * (i % 2 == 0)
        filtros.append(f"[{i}:v]scale=1188:2112,zoompan=z='min({z}+0.0006*on,1.08)':d={int((d+0.4)*30)}:s=1080x1920:fps=30,"
                       f"format=yuv420p,setsar=1[v{i}]")
    cad, t = "[v0]", duracoes[0]
    for i in range(1, len(quadros)):
        filtros.append(f"{cad}[v{i}]xfade=transition=fade:duration=0.4:offset={t:.2f}[x{i}]")
        cad, t = f"[x{i}]", t + duracoes[i]
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *ent, "-filter_complex", ";".join(filtros), "-map", cad,
                    "-c:v", "libx264", "-crf", "18", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(saida)], check=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("lote"); ap.add_argument("saida")
    ap.add_argument("--repo", type=Path, required=True); ap.add_argument("--telas", type=Path, required=True)
    ap.add_argument("--fontes", type=Path, required=True, help="pasta node_modules/@fontsource")
    args = ap.parse_args()
    lote = json.loads(Path(args.lote).read_text())
    cat = catalogo(args.repo); out = Path(args.saida); out.mkdir(parents=True, exist_ok=True)
    trabalhos, reels = [], []
    for peca in lote["pecas"]:
        d = out / peca["id"]; (d / "assets").mkdir(parents=True, exist_ok=True); (d / "fontes").mkdir(exist_ok=True)
        t, x, mao = ID.FONTES[peca["fontes"]]
        for fam in {t, x, mao} - {None}:
            for arq in (args.fontes / fam / "files").glob(f"{fam}-latin-*-*.woff2"):
                shutil.copy(arq, d / "fontes" / arq.name)
        shutil.copy(args.repo / "plantia/static/pwa/planet-ia-512.png", d / "assets/simbolo.png")
        w, h = ID.FORMATOS[peca["formato"]]
        cenas = peca["cenas"] if peca["formato"] == "reel" else [peca]
        quadros = []
        for n, cena in enumerate(cenas, 1):
            m = preparar(cat, args, d, cena, n)
            corpo = ID.LAYOUTS[cena["layout"]](cena, m)
            hf = d / (f"cena-{n}.html" if peca["formato"] == "reel" else "arte.html")
            hf.write_text(html(peca, w, h, corpo))
            png = hf.with_suffix(".png"); trabalhos.append((hf, png, w, h)); quadros.append(png)
            peca.setdefault("_creditos", []).extend(
                f"{v['nome']} ({v['especie']}): {v['autor']}, {v['licenca']}, {v['fonte']}"
                for v in ([m["foto"]] if "foto" in m else []) + m.get("fotos", []))
        if peca["formato"] == "reel":
            reels.append((peca, d, quadros))
    renderizar(trabalhos)
    for peca in lote["pecas"]:
        d = out / peca["id"]
        if peca["formato"] != "reel":
            nome = "story.jpg" if peca["formato"] == "story" else "arte.jpg"
            Image.open(d / "arte.png").convert("RGB").save(d / nome, quality=92)
    for peca, d, quadros in reels:
        (d / "quadros").mkdir(exist_ok=True)
        for q in quadros:
            Image.open(q).convert("RGB").save(d / "quadros" / (q.stem + ".jpg"), quality=90)
        Image.open(quadros[peca.get("capa_cena", 1) - 1]).convert("RGB").save(d / "capa.jpg", quality=92)  # capa = cena escolhida
        montar_reel(quadros, [c.get("duracao", 3.0) for c in peca["cenas"]], d / "reel.mp4")
    for peca in lote["pecas"]:
        d = out / peca["id"]
        meta = {k: peca[k] for k in ("id", "formato", "layout", "paleta", "fontes", "legenda", "cta", "link_destino") if k in peca}
        if peca["formato"] == "reel":
            meta["layout"] = "reel(" + "+".join(c["layout"].replace("cena_", "") for c in peca["cenas"]) + ")"
        meta.update({"aprovada": False, "creditos": sorted(set(peca.get("_creditos", []))),
                     "fotos": sorted({c.get("foto") for c in peca.get("cenas", [peca]) if c.get("foto")} |
                                     {s for c in peca.get("cenas", [peca]) for s in c.get("fotos", [])}),
                     "layouts": [c["layout"] for c in peca.get("cenas", [peca])]})
        if peca["formato"] == "reel":
            meta["roteiro"] = peca["roteiro"]
        (d / "peca.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1))
    print(f"{len(lote['pecas'])} peças em {out} (todas com aprovada=false)")


if __name__ == "__main__":
    main()
