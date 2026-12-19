#!/usr/bin/env python3
"""Publica UMA peça da campanha PLANET-IA de 19/12/2026 no Instagram e no Facebook.

Uso:  python3 marketing/2026-12-19/publicar.py ITEM [--teste]
  ITEM     id da peça (ex.: 01). Lê pecas.json da mesma pasta.
  --teste  só valida: cria containers/uploads NÃO publicados e não grava status.

O token NÃO fica em nenhum arquivo: o proxy do ambiente injeta o cabeçalho
Authorization nas chamadas a graph.facebook.com. O token da Página é obtido
na hora pela API e nunca é impresso.

Idempotência: cada rede tem seu arquivo em status/ITEM.json. Se a rede já
consta como publicada, ela é pulada. Antes de publicar Feed/Reel no Instagram,
confere também as últimas mídias pela legenda, para não duplicar.
"""
import json, sys, time, pathlib, urllib.parse, urllib.request, urllib.error, datetime

API = "https://graph.facebook.com/v26.0"
IG_ID = "17841427704855348"
PAGE_ID = "1415332478340400"
BASE = pathlib.Path(__file__).resolve().parent
RAW = "https://raw.githubusercontent.com/jonaslicurgo/plantIA-original/claude/marketing-19-12/marketing/2026-12-19/midia/"


def call(method, path, params=None, token=None, host=API):
    params = dict(params or {})
    if token:
        params["access_token"] = token
    data = urllib.parse.urlencode(params).encode()
    url = host + path
    if method == "GET":
        url += ("?" + data.decode()) if data else ""
        data = None
    req = urllib.request.Request(url, data=data, method=method)
    try:
        with urllib.request.urlopen(req, timeout=180) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        body = e.read().decode(errors="replace")
        raise RuntimeError(f"{method} {path} -> HTTP {e.code}: {body[:600]}")


def page_token():
    t = call("GET", f"/{PAGE_ID}", {"fields": "access_token"}).get("access_token")
    if not t:
        raise RuntimeError("sem token da Página")
    return t


def wait_container(cid, limit=300):
    t0 = time.time()
    while time.time() - t0 < limit:
        s = call("GET", f"/{cid}", {"fields": "status_code,status"})
        if s.get("status_code") == "FINISHED":
            return
        if s.get("status_code") in ("ERROR", "EXPIRED"):
            raise RuntimeError(f"container {cid}: {s}")
        time.sleep(10)
    raise RuntimeError(f"container {cid} não terminou em {limit}s")


def ig_already(caption):
    if not caption:
        return None
    media = call("GET", f"/{IG_ID}/media", {"fields": "id,caption,permalink", "limit": 15}).get("data", [])
    for m in media:
        if (m.get("caption") or "").strip()[:60] == caption.strip()[:60]:
            return m
    return None


def publish_ig(p, teste):
    fmt = p["formato"]
    params = {}
    if fmt == "feed":
        params = {"image_url": RAW + p["imagem"], "caption": p["legenda"]}
    elif fmt == "story":
        params = {"image_url": RAW + p["imagem"], "media_type": "STORIES"}
    elif fmt == "reel":
        params = {"video_url": RAW + p["video"], "cover_url": RAW + p["imagem"], "media_type": "REELS",
                  "caption": p["legenda"], "share_to_feed": "true"}
    if not teste and fmt != "story":
        dup = ig_already(p.get("legenda"))
        if dup:
            return {"id": dup["id"], "permalink": dup.get("permalink"), "obs": "já existia; não publicado de novo"}
    cid = call("POST", f"/{IG_ID}/media", params)["id"]
    wait_container(cid)
    if teste:
        return {"container": cid, "teste": "container FINISHED, não publicado"}
    mid = call("POST", f"/{IG_ID}/media_publish", {"creation_id": cid})["id"]
    info = call("GET", f"/{mid}", {"fields": "permalink,timestamp,media_product_type"})
    return {"id": mid, "permalink": info.get("permalink"), "timestamp": info.get("timestamp")}


def publish_fb(p, teste):
    pt = page_token()
    fmt = p["formato"]
    if fmt == "feed":
        if teste:
            r = call("POST", f"/{PAGE_ID}/photos", {"url": RAW + p["imagem"], "published": "false", "temporary": "true"}, pt)
            call("DELETE", f"/{r['id']}", token=pt)
            return {"teste": "upload não publicado ok e apagado"}
        r = call("POST", f"/{PAGE_ID}/photos", {"url": RAW + p["imagem"], "message": p["legenda"]}, pt)
        pid = r.get("post_id") or r["id"]
    elif fmt == "story":
        ph = call("POST", f"/{PAGE_ID}/photos", {"url": RAW + p["imagem"], "published": "false"}, pt)["id"]
        if teste:
            call("DELETE", f"/{ph}", token=pt)
            return {"teste": "upload não publicado ok e apagado"}
        r = call("POST", f"/{PAGE_ID}/photo_stories", {"photo_id": ph}, pt)
        pid = r.get("post_id") or r.get("id")
    elif fmt == "reel":
        if teste:
            r = call("POST", f"/{PAGE_ID}/videos", {"file_url": RAW + p["video"], "published": "false",
                                                    "description": "teste"}, pt)
            time.sleep(5)
            call("DELETE", f"/{r['id']}", token=pt)
            return {"teste": "vídeo não publicado aceito e apagado"}
        r = call("POST", f"/{PAGE_ID}/videos", {"file_url": RAW + p["video"], "description": p["legenda"],
                                                "title": p["titulo"]}, pt)
        pid = r["id"]
    out = {"id": pid}
    try:
        info = call("GET", f"/{pid}", {"fields": "permalink_url,created_time"}, pt)
        out["permalink"] = info.get("permalink_url")
    except Exception:
        pass
    return out


def main():
    item, teste = sys.argv[1], "--teste" in sys.argv
    pecas = {p["id"]: p for p in json.load(open(BASE / "pecas.json", encoding="utf-8"))}
    p = pecas[item]
    if not p.get("aprovada"):
        print(json.dumps({"item": item, "resultado": "NÃO PUBLICADA: peça não aprovada", "motivo": p.get("pendencia")}, ensure_ascii=False))
        return 0
    st_file = BASE / "status" / f"{item}.json"
    st = json.loads(st_file.read_text()) if st_file.exists() else {}
    ok = True
    for rede, fn in (("instagram", publish_ig), ("facebook", publish_fb)):
        if not teste and st.get(rede, {}).get("publicado"):
            continue
        try:
            r = fn(p, teste)
            r["publicado"] = not teste
        except Exception as e:
            ok = False
            r = {"publicado": False, "erro": str(e)}
        r["em"] = datetime.datetime.now(datetime.timezone.utc).isoformat()
        st[rede] = r
        if not teste:
            st_file.write_text(json.dumps(st, ensure_ascii=False, indent=1))
    print(json.dumps({"item": item, "teste": teste, **st}, ensure_ascii=False, indent=1))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
