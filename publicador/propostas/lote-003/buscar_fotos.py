import json, sys, urllib.request, urllib.parse
from pathlib import Path
from PIL import Image
OUT = Path(sys.argv[1]); OUT.mkdir(parents=True, exist_ok=True)
especies = sys.argv[2:]
reg = {}
LIC = {"cc0": "CC0 (domínio público)", "cc-by": "CC BY 4.0"}
def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "planetia-estudio/1.0"})
    return urllib.request.urlopen(req, timeout=60).read()
for sid in especies:
    nome = sid.replace("-", " ").capitalize()
    q = urllib.parse.urlencode({"taxon_name": nome, "quality_grade": "research", "photo_license": "cc0,cc-by",
                                "photos": "true", "per_page": 30, "order_by": "votes"})
    obs = json.loads(get("https://api.inaturalist.org/v1/observations?" + q))["results"]
    feito = False
    for o in obs:
        if (o.get("taxon") or {}).get("name", "").lower() != nome.lower():
            continue
        for ph in o["photos"]:
            lic = (ph.get("license_code") or "").lower()
            if lic not in LIC:
                continue
            url = ph["url"].replace("square", "original")
            dest = OUT / f"{sid}.jpg"
            dest.write_bytes(get(url))
            im = Image.open(dest)
            if min(im.size) < 1200:
                continue
            im.convert("RGB").save(dest, quality=92)
            autor = o["user"].get("name") or o["user"]["login"]
            reg[sid] = {"arquivo": f"fotos/{sid}.jpg", "autor": autor if lic != "cc0" else (autor or "iNaturalist"),
                        "licenca": LIC[lic], "fonte": f"https://www.inaturalist.org/observations/{o['id']}",
                        "foto_id": ph["id"], "taxon_inat": o["taxon"]["name"], "grau": "research", "w": im.size[0], "h": im.size[1]}
            feito = True
            break
        if feito:
            break
    print(sid, "OK" if feito else "SEM FOTO", reg.get(sid, {}).get("licenca"), reg.get(sid, {}).get("w"))
(OUT / "fotos.json").write_text(json.dumps(reg, ensure_ascii=False, indent=1))
