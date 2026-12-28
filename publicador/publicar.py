#!/usr/bin/env python3
"""Publicador permanente da PLANET-IA (Instagram + Facebook).

Roda em tarefas agendadas na nuvem (sem computador ligado e sem sessão aberta).
Lê a fila em publicador/fila/AAAA-MM-DD/<peça>/peca.json e publica o que venceu.

Uso:
  python3 publicador/publicar.py --pendentes        publica o que venceu (uso normal)
  python3 publicador/publicar.py --pendentes --teste valida tudo SEM publicar
  python3 publicador/publicar.py --saude             confere token, permissões e contas
  python3 publicador/publicar.py --pendentes --teste --dir exemplo   testa as peças de exemplo

Regras:
- Publica peças com horário <= agora + 5 min e no máximo ATRASO_MAX depois do horário.
- Cada rede é independente; o estado fica em publicador/estado/<chave>.json.
- Nunca duplica: rede marcada como publicada é pulada; antes de publicar,
  confere as mídias recentes (legenda no Feed/Reel, horário nos Stories).
- Falhas temporárias: até 3 tentativas imediatas; falhas restantes são retomadas
  nas execuções seguintes (até MAX_RODADAS), com espera crescente (backoff) entre rodadas.
  Falhas permanentes (validação, permissão, mídia inválida) não são repetidas: geram alerta.
- Monitoramento (monitor.py): trava de execução (estado/publicador.lock, expira em LOCK_EXPIRA), estado
  "em andamento" gravado antes da etapa final (container/vídeo), retomada sem criar outro, peça fora
  da janela marcada "perdida" com alerta. Verificação: python3 publicador/monitor.py --verificar.
- Tudo vai para publicador/registros/AAAA-MM.jsonl. Linhas "ALERTA" na saída
  indicam algo que precisa de atenção humana.
- O token não fica em arquivo: o proxy do ambiente injeta o cabeçalho
  Authorization em graph.facebook.com. O token da Página é pedido na hora.
"""
import datetime, json, os, pathlib, re, sys, time, urllib.error, urllib.parse, urllib.request
from zoneinfo import ZoneInfo

API = "https://graph.facebook.com/v26.0"
IG_ID = "17841427704855348"
PAGE_ID = "1415332478340400"
TZ = ZoneInfo("America/Sao_Paulo")
RAIZ = pathlib.Path(__file__).resolve().parent
FILA, ESTADO, REG = RAIZ / "fila", RAIZ / "estado", RAIZ / "registros"
RAW = "https://raw.githubusercontent.com/jonaslicurgo/plantIA-original/publicador/publicador/"
# REGRA OBRIGATÓRIA DA CAMPANHA: toda publicação leva o público para a página de vendas.
LINK_VENDAS = "https://planet.meuqi.ia.br"
LINKS_PROIBIDOS = ("plantia-original-production.up.railway.app", "app-planet.meuqi.ia.br",
                   "pagina-vendas-production-cddf3a5a.up.railway.app")
CTA_BIO = ("link na bio", "link do perfil", "link no perfil")
# REGRA PERMANENTE DE MARKETING (proprietário, 20/12/2026): toda peça apresenta o PLANET-IA como APLICATIVO
# de inteligência artificial que analisa fotos de plantas e convida a experimentar grátis. Ver REGRA-MARKETING.md.
REGRA_APP_DESDE = "2026-12-20"
REGRA_APP = (
    (re.compile(r"planet-?ia", re.I), "sem o nome PLANET-IA"),
    (re.compile(r"\baplicativo\b|\bapp\b", re.I), "não apresenta o PLANET-IA como aplicativo"),
    (re.compile(r"\bfoto", re.I), "não cita a análise por foto"),
    (re.compile(r"gr[aá]tis|gratuit", re.I), "sem convite para experimentar grátis"),
)
PROMESSAS_PROIBIDAS = (
    (re.compile(r"\bcur(a|ar|am|ou|ativ[oa]s?)\b|\bcicatriza|\brem[eé]dio\b|propriedades? (medicinais|terap[eê]uticas)", re.I),
     "alegação médica ou terapêutica"),
    (re.compile(r"diagn[oó]stico (m[eé]dico|garantido|certo|preciso)|\bgarantid[oa]s?\b|\bgarantimos\b|\b100 ?%", re.I),
     "promessa ou garantia de diagnóstico"),
    (re.compile(r"seguro para (consumo|comer|ingerir)|segura para (consumo|comer|ingerir)|pode (comer|ingerir|consumir)|\bcomest[ií]ve(l|is)\b|\bsem riscos?\b", re.I),
     "afirmação de segurança para consumo"),
)
ANTECEDENCIA = datetime.timedelta(minutes=5)
ATRASO_MAX = datetime.timedelta(hours=6)
MAX_RODADAS = 4
LOCK_EXPIRA = datetime.timedelta(minutes=30)
BACKOFF_BASE_MIN, BACKOFF_MAX_MIN = 5, 60
PERSISTIR = [lambda: None]  # gancho para gravar o estado da peça em andamento (definido em processar)
TEMPORARIOS = {1, 2, 4, 17, 32, 341, 368, 613, 9004, 9007, -1}
ALERTAS = []


def agora():
    return datetime.datetime.now(TZ)


def log(evento, **dados):
    REG.mkdir(parents=True, exist_ok=True)
    linha = {"em": agora().isoformat(timespec="seconds"), "evento": evento, **dados}
    with open(REG / f"{agora():%Y-%m}.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(linha, ensure_ascii=False) + "\n")


def alerta(msg):
    ALERTAS.append(msg)
    log("alerta", mensagem=msg)


def salvar_estado(arq, est):
    """Gravação atômica do estado (nunca deixa arquivo pela metade)."""
    arq.parent.mkdir(parents=True, exist_ok=True)
    est["atualizado_em"] = agora().isoformat(timespec="seconds")
    tmp = arq.with_name(arq.name + f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps(est, ensure_ascii=False, indent=1))
    os.replace(tmp, arq)


def caminho_lock():
    return ESTADO / "publicador.lock"


def idade_lock(lock):
    """Idade da trava pelo horário gravado DENTRO do arquivo (o mtime muda a cada clone/checkout do git,
    o que faria uma trava esquecida no repositório parecer sempre nova). Sem horário legível → mtime."""
    try:
        d = json.loads(lock.read_text())
        ts = d.get("renovado") or d.get("desde")
        if ts:
            return (agora() - datetime.datetime.fromisoformat(ts)).total_seconds()
    except ValueError:
        pass
    return time.time() - lock.stat().st_mtime


def adquirir_lock():
    """Trava de execução concorrente: cria o arquivo de forma atômica; trava velha (> LOCK_EXPIRA) é desfeita.
    Devolve o token da trava ou None se outra execução está ativa."""
    ESTADO.mkdir(parents=True, exist_ok=True)
    lock, token = caminho_lock(), f"{os.getpid()}-{time.time_ns()}"
    for _ in range(3):
        try:
            fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            try:
                idade = idade_lock(lock)
            except FileNotFoundError:
                continue
            if idade <= LOCK_EXPIRA.total_seconds():
                return None
            try:  # rename é atômico: só uma execução consegue remover a trava velha
                os.rename(lock, lock.with_name(f"publicador.lock.velha.{token}"))
                os.unlink(lock.with_name(f"publicador.lock.velha.{token}"))
                log("lock_expirado", idade_s=int(idade))
            except FileNotFoundError:
                pass
            continue
        with os.fdopen(fd, "w") as f:
            json.dump({"token": token, "pid": os.getpid(), "desde": agora().isoformat(timespec="seconds")}, f)
        return token
    return None


def renovar_lock():
    try:
        lock = caminho_lock()
        d = json.loads(lock.read_text())
        d["renovado"] = agora().isoformat(timespec="seconds")
        lock.write_text(json.dumps(d))
    except (OSError, ValueError):
        pass


def liberar_lock(token):
    try:
        if json.loads(caminho_lock().read_text()).get("token") == token:
            caminho_lock().unlink()
    except (OSError, ValueError):
        pass


def origem_indisponivel(corpo):
    """A Meta não conseguiu buscar o arquivo porque o servidor de mídia estava fora (5xx ou 429): falha passageira,
    mesmo quando a resposta diz retriable=false."""
    try:
        d = json.loads(corpo).get("debug_info", {})
    except Exception:
        return False
    return d.get("type") == "FileUrlProcessingError" and bool(re.search(r"status code: (5\d\d|429)", str(d.get("message", ""))))


class ErroMeta(RuntimeError):
    def __init__(self, msg, temporario):
        super().__init__(msg)
        self.temporario = temporario


def call(method, path, params=None, token=None, host=API, headers=None, tentativas=3):
    params = dict(params or {})
    if token:
        params["access_token"] = token
    data = urllib.parse.urlencode(params).encode()
    url = host + path
    if method == "GET":
        url += ("?" + data.decode()) if data else ""
        data = None
    for i in range(tentativas):
        req = urllib.request.Request(url, data=data, method=method, headers=headers or {})
        try:
            with urllib.request.urlopen(req, timeout=180) as r:
                return json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e:
            corpo = e.read().decode(errors="replace")
            try:
                err = json.loads(corpo).get("error", {})
            except Exception:
                err = {}
            temp = e.code >= 500 or e.code == 429 or err.get("code") in TEMPORARIOS or err.get("is_transient") or origem_indisponivel(corpo)
            erro = ErroMeta(f"{method} {path} -> HTTP {e.code}: {corpo[:500]}", bool(temp))
        except (urllib.error.URLError, TimeoutError) as e:
            erro = ErroMeta(f"{method} {path} -> rede: {e}", True)
        if not erro.temporario or i == tentativas - 1:
            raise erro
        time.sleep(15 * (i + 1))


def token_pagina():
    t = call("GET", f"/{PAGE_ID}", {"fields": "access_token"}).get("access_token")
    if not t:
        raise ErroMeta("token da Página indisponível", False)
    return t


def esperar_container(cid, limite=420):
    t0 = time.time()
    while time.time() - t0 < limite:
        s = call("GET", f"/{cid}", {"fields": "status_code,status"})
        if s.get("status_code") == "FINISHED":
            return
        if s.get("status_code") in ("ERROR", "EXPIRED"):
            raise ErroMeta(f"container {cid}: {s}", False)
        time.sleep(10)
    raise ErroMeta(f"container {cid} não terminou em {limite}s", True)


# ---------- Instagram ----------
def _ts(v):
    if isinstance(v, (int, float)) or (isinstance(v, str) and v.isdigit()):
        return datetime.datetime.fromtimestamp(int(v), datetime.timezone.utc)
    return datetime.datetime.strptime(v.replace("Z", "+0000"), "%Y-%m-%dT%H:%M:%S%z")


def _janela(p):
    """Stories não têm legenda: considera publicado qualquer Story criado a partir de 5 min antes do horário."""
    return p["_quando"] - ANTECEDENCIA


def _mesmo_texto(a, b):
    return bool(a) and (a or "").strip()[:60] == (b or "").strip()[:60]


def ids_de_outras(p, rede):
    """Ids já registrados por OUTRAS peças: um Story de outra peça não prova que este foi publicado."""
    ids = set()
    for arq in ESTADO.glob("*.json"):
        if arq.stem == p.get("_chave"):
            continue
        try:
            e = json.loads(arq.read_text(encoding="utf-8")).get(rede) or {}
        except Exception:
            continue
        if isinstance(e, dict) and e.get("id"):
            ids.add(str(e["id"]))
    return ids


def ig_existente(p):
    if p["formato"] == "story":
        outras = ids_de_outras(p, "instagram")
        for s in call("GET", f"/{IG_ID}/stories", {"fields": "id,timestamp,permalink"}).get("data", []):
            if _ts(s["timestamp"]) >= _janela(p) and str(s["id"]) not in outras:
                return s
        return None
    for m in call("GET", f"/{IG_ID}/media", {"fields": "id,caption,permalink", "limit": 25}).get("data", []):
        if _mesmo_texto(p.get("legenda"), m.get("caption")):
            return m
    return None


def fb_existente(p, pt):
    legenda = p.get("legenda_facebook") or p.get("legenda")
    if p["formato"] == "story":
        outras = ids_de_outras(p, "facebook")
        for s in call("GET", f"/{PAGE_ID}/stories", {}, pt).get("data", []):
            t = s.get("creation_time") or s.get("created_time")
            sid = s.get("post_id") or s.get("id")
            if t and _ts(t) >= _janela(p) and str(sid) not in outras and str(s.get("id")) not in outras:
                return {"id": sid}
        return None
    if p["formato"] == "reel":
        itens = call("GET", f"/{PAGE_ID}/video_reels", {"fields": "id,description,permalink_url", "limit": 25}, pt)
        campo = "description"
    else:
        itens = call("GET", f"/{PAGE_ID}/published_posts", {"fields": "id,message,permalink_url", "limit": 25}, pt)
        campo = "message"
    for m in itens.get("data", []):
        if _mesmo_texto(legenda, m.get(campo)):
            return {"id": m["id"], "permalink": m.get("permalink_url")}
    return None


def publicar_ig(p, url, teste, est):
    if not teste:
        ja = ig_existente(p)
        if ja:
            return {"id": ja["id"], "permalink": ja.get("permalink"), "obs": "já estava publicado"}
    f = p["formato"]
    if f == "feed":
        params = {"image_url": url(p["imagem"]), "caption": p["legenda"]}
    elif f == "story":
        params = {"image_url": url(p["imagem"]), "media_type": "STORIES"}
    else:
        params = {"video_url": url(p["video"]), "media_type": "REELS", "caption": p["legenda"], "share_to_feed": "true"}
        if p.get("imagem"):
            params["cover_url"] = url(p["imagem"])
        m = p.get("musica_instagram")
        if m and not est.get("sem_musica"):
            # música da biblioteca comercial do Instagram anexada pela plataforma (não vai no arquivo);
            # o vídeo enviado é a versão só com narração e efeitos
            params["video_url"] = url(p.get("video_instagram") or p["video"])
            params["audio_configuration"] = json.dumps({"audio_id": str(m["audio_id"]), "audio_volume": int(m.get("audio_volume", 30)),
                                                        "video_volume": int(m.get("video_volume", 100))})
    cid = None if teste else est.get("container")
    if cid:  # retomada: reaproveita o container já criado em vez de criar outro
        s = call("GET", f"/{cid}", {"fields": "status_code"})
        if s.get("status_code") == "PUBLISHED":
            # já publicado, mas a mídia ainda não apareceu na listagem: nunca criar outro container
            raise ErroMeta(f"container {cid} já publicado; mídia ainda não localizada (nova conferência na próxima rodada)", True)
        if s.get("status_code") in ("ERROR", "EXPIRED"):
            log("container_descartado", chave=p["_chave"], rede="instagram", container=cid, status=s.get("status_code"))
            cid = None
        else:
            log("retomada", chave=p["_chave"], rede="instagram", container=cid)
    if not cid:
        try:
            cid = call("POST", f"/{IG_ID}/media", params)["id"]
        except ErroMeta as e:
            if "audio_configuration" not in params or e.temporario:
                raise
            # música recusada (indisponível, região, conta): publica a versão com a trilha própria, sem música anexada
            alerta(f"{p['_chave']}: música do Instagram recusada ({str(e)[:200]}); publicando com a trilha própria")
            est["sem_musica"] = True
            params.pop("audio_configuration")
            params["video_url"] = url(p["video"])
            if p.get("legenda_sem_musica"):
                params["caption"] = p["legenda_sem_musica"]
            cid = call("POST", f"/{IG_ID}/media", params)["id"]
        if not teste:
            est.update(container=cid, etapa="container_criado", iniciado_em=agora().isoformat(timespec="seconds"))
            PERSISTIR[0]()
    esperar_container(cid)
    if teste:
        return {"teste": f"container {cid} FINISHED (não publicado)"}
    ja = ig_existente(p)  # última conferência antes do passo irreversível
    if ja:
        return {"id": ja["id"], "permalink": ja.get("permalink"), "obs": "já estava publicado"}
    est.update(etapa="publicando", tentou_em=agora().isoformat())
    PERSISTIR[0]()
    mid = call("POST", f"/{IG_ID}/media_publish", {"creation_id": cid}, tentativas=1)["id"]
    info = call("GET", f"/{mid}", {"fields": "permalink,timestamp"})
    return {"id": mid, "permalink": info.get("permalink")}


# ---------- Facebook ----------
def fb_reel(pt, p, url, estado_video, est=None):
    est = est if (est is not None and estado_video == "PUBLISHED") else {}
    incerto = est.get("etapa") == "reel_finalizando"  # a finalização pode ou não ter chegado à Meta
    if est.get("etapa") in ("reel_finalizado", "reel_finalizando") and est.get("video_id"):
        vid = est["video_id"]  # retomada: nunca cria outro vídeo; só acompanha o processamento
        log("retomada", chave=p["_chave"], rede="facebook", video_id=vid)
    else:
        vid = call("POST", f"/{PAGE_ID}/video_reels", {"upload_phase": "start"}, pt)["video_id"]
        est.update(video_id=vid, etapa="reel_iniciado", iniciado_em=agora().isoformat(timespec="seconds"))
        PERSISTIR[0]()
        up = call("POST", f"/video-upload/v26.0/{vid}", host="https://rupload.facebook.com",
                  headers={"Authorization": "OAuth " + pt, "file_url": url(p["video"])})
        if not up.get("success"):
            raise ErroMeta(f"envio do vídeo: {up}", True)
        est.update(etapa="reel_finalizando", tentou_em=agora().isoformat())
        PERSISTIR[0]()
        call("POST", f"/{PAGE_ID}/video_reels", {"upload_phase": "finish", "video_id": vid, "video_state": estado_video,
                                                 "description": p.get("legenda_facebook") or p["legenda"]}, pt)
        est["etapa"] = "reel_finalizado"
        PERSISTIR[0]()
    for _ in range(40):
        try:
            s = call("GET", f"/{vid}", {"fields": "status"}, pt, tentativas=1).get("status", {})
        except ErroMeta:
            time.sleep(10)  # o vídeo pode demorar alguns segundos para aparecer
            continue
        if s.get("video_status") == "error":
            raise ErroMeta(f"Reel com erro: {s}", False)
        if s.get("video_status") in ("ready", "published") or s.get("publishing_phase", {}).get("status") == "complete":
            break
        time.sleep(10)
    else:
        if incerto:
            raise ErroMeta(f"Reel {vid} sem confirmação de publicação (nova conferência na próxima rodada)", True)
    return vid


def publicar_fb(p, url, teste, est):
    pt = token_pagina()
    f, legenda = p["formato"], p.get("legenda_facebook") or p.get("legenda")
    if not teste:
        ja = fb_existente(p, pt)
        if ja:
            return {**ja, "obs": "já estava publicado"}
    if f == "feed":
        if teste:
            r = call("POST", f"/{PAGE_ID}/photos", {"url": url(p["imagem"]), "published": "false"}, pt)
            call("DELETE", f"/{r['id']}", token=pt)
            return {"teste": "foto enviada sem publicar e apagada"}
        r = call("POST", f"/{PAGE_ID}/photos", {"url": url(p["imagem"]), "message": legenda}, pt, tentativas=1)
        pid = r.get("post_id") or r["id"]
    elif f == "story":
        foto = call("POST", f"/{PAGE_ID}/photos", {"url": url(p["imagem"]), "published": "false"}, pt)["id"]
        if teste:
            call("DELETE", f"/{foto}", token=pt)
            return {"teste": "foto do Story enviada sem publicar e apagada"}
        r = call("POST", f"/{PAGE_ID}/photo_stories", {"photo_id": foto}, pt, tentativas=1)
        pid = r.get("post_id") or r.get("id")
    else:
        vid = fb_reel(pt, p, url, "DRAFT" if teste else "PUBLISHED", est)
        if teste:
            try:
                call("DELETE", f"/{vid}", token=pt)
                return {"teste": "Reel enviado como rascunho e apagado"}
            except ErroMeta:
                return {"teste": f"Reel enviado como rascunho (id {vid}); rascunho não visível ao público"}
        pid = vid
    out = {"id": pid}
    try:
        out["permalink"] = call("GET", f"/{pid}", {"fields": "permalink_url"}, pt).get("permalink_url")
    except Exception:
        pass
    return out


# ---------- fila ----------
def carregar_fila(base=None):
    for arq in sorted((base or FILA).glob("*/*/peca.json")):
        p = json.loads(arq.read_text(encoding="utf-8"))
        p["_pasta"] = arq.parent
        p["_chave"] = f"{arq.parent.parent.name}_{arq.parent.name}"
        p["_quando"] = datetime.datetime.fromisoformat(f"{p['data']}T{p['hora']}").replace(tzinfo=TZ)
        yield p


def link_vendas_ok():
    try:
        req = urllib.request.Request(LINK_VENDAS, headers={"User-Agent": "PlanetIA-publicador/1.0"})
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status == 200 and b"PLANET-IA" in r.read(200000)
    except Exception:
        return False


def regra_link(p):
    """Feed/Reel: Instagram com chamada para o link da bio; Facebook com o link de vendas clicável.
    Story: a Meta não permite figurinha de link por API; exige a chamada para o link da bio aplicada na arte."""
    erros = []
    if p.get("formato") == "story":
        # A API da Meta não permite figurinha de link: a chamada para o link da bio vai na arte
        # (publicador/cta_story.py) e o link da bio aponta para a página de vendas.
        if not p.get("cta_na_arte"):
            erros.append("Story sem a chamada para o link da bio na arte (aplique publicador/cta_story.py)")
        return erros
    ig = (p.get("legenda") or "").lower()
    fb = p.get("legenda_facebook") or p.get("legenda") or ""
    if not any(c in ig for c in CTA_BIO):
        erros.append("legenda do Instagram sem chamada para o link da bio")
    if LINK_VENDAS not in fb:
        erros.append(f"legenda do Facebook sem o link de vendas {LINK_VENDAS}")
    for proibido in LINKS_PROIBIDOS:
        if proibido in ig or proibido in fb:
            erros.append(f"legenda com endereço técnico proibido ({proibido})")
    return erros


# Dimensões exigidas por formato (largura, altura). Feed aceita 4:5 e 1:1.
DIMENSOES = {"feed": {(1080, 1350), (1080, 1080)}, "story": {(1080, 1920)}, "reel": {(1080, 1920)}}


def dimensoes_imagem(caminho):
    """(largura, altura) de JPEG ou PNG sem bibliotecas externas; None se não reconhecer."""
    dados = pathlib.Path(caminho).read_bytes()
    if dados[:8] == b"\x89PNG\r\n\x1a\n":
        return int.from_bytes(dados[16:20], "big"), int.from_bytes(dados[20:24], "big")
    if dados[:2] == b"\xff\xd8":
        i = 2
        while i + 9 < len(dados):
            if dados[i] != 0xFF:
                i += 1
                continue
            marca = dados[i + 1]
            if marca in (0xD8, 0x01) or 0xD0 <= marca <= 0xD7:
                i += 2
                continue
            tam = int.from_bytes(dados[i + 2:i + 4], "big")
            if marca in (0xC0, 0xC1, 0xC2):
                return int.from_bytes(dados[i + 7:i + 9], "big"), int.from_bytes(dados[i + 5:i + 7], "big")
            i += 2 + tam
    return None


def regra_dimensoes(p):
    esperado = DIMENSOES.get(p.get("formato"))
    arq = p.get("_pasta") and p.get("imagem") and p["_pasta"] / p["imagem"]
    if not esperado or not arq or not arq.exists():
        return []
    tam = dimensoes_imagem(arq)
    if tam is None:
        return [f"imagem em formato não reconhecido: {p['imagem']}"]
    if tam not in esperado:
        return [f"imagem {p['imagem']} com {tam[0]}x{tam[1]}; esperado " + " ou ".join(f"{w}x{h}" for w, h in sorted(esperado))]
    return []


def regra_marketing(p):
    """Regra permanente (a partir de REGRA_APP_DESDE). Feed/Reel: conferida nas duas legendas.
    Story: a arte é conferida na revisão humana, que registra "regra_marketing": true no peca.json."""
    if str(p.get("data") or "") < REGRA_APP_DESDE:
        return []
    erros = []
    textos = [p.get("titulo") or ""]
    if p.get("formato") == "story":
        if p.get("regra_marketing") is not True:
            erros.append('Story sem a conferência da regra de marketing do aplicativo ("regra_marketing": true)')
    else:
        for rede, txt in (("Instagram", p.get("legenda") or ""), ("Facebook", p.get("legenda_facebook") or p.get("legenda") or "")):
            textos.append(txt)
            for padrao, motivo in REGRA_APP:
                if not padrao.search(txt):
                    erros.append(f"legenda do {rede} {motivo}")
    for padrao, motivo in PROMESSAS_PROIBIDAS:
        if any(padrao.search(t) for t in textos):
            erros.append(f"texto com {motivo}")
    return erros


AUDITORIA_DESDE = "2026-12-29"  # peças a partir desta data só entram com auditoria criativa independente aprovada
CRITERIOS_AUDITORIA = ("qualidade_visual", "legibilidade", "originalidade", "clareza", "interesse", "fidelidade_marca",
                       "informacao_correta", "adequacao_plataforma")


def regra_auditoria(p):
    """Exige auditoria.json (skill auditoria-criativa): veredito APROVADA, auditor independente, notas 1–5 com média ≥ 4
    e nenhuma < 3, e sha256 dos arquivos iguais aos auditados. Peças anteriores a AUDITORIA_DESDE não mudam."""
    if str(p.get("data", "")) < AUDITORIA_DESDE:
        return []
    arq = p["_pasta"] / "auditoria.json"
    if not arq.exists():
        return ["sem auditoria criativa independente (auditoria.json)"]
    try:
        a = json.loads(arq.read_text())
    except ValueError:
        return ["auditoria.json ilegível"]
    erros = []
    if a.get("veredito") != "APROVADA":
        erros.append(f"auditoria: veredito {a.get('veredito')!r}")
    if not a.get("auditor") or a.get("auditor") == a.get("produzido_por"):
        erros.append("auditoria: auditor ausente ou igual ao produtor")
    notas = a.get("notas", {})
    falta = [c for c in CRITERIOS_AUDITORIA if not isinstance(notas.get(c), (int, float))]
    if p.get("formato") == "reel" and not isinstance(notas.get("edicao_video"), (int, float)):
        falta.append("edicao_video")
    if falta:
        erros.append("auditoria: notas ausentes: " + ", ".join(falta))
    elif min(notas.values()) < 3 or sum(notas.values()) / len(notas) < 4:
        erros.append("auditoria: notas abaixo do mínimo (média 4, nenhuma < 3)")
    import hashlib
    for campo in ("imagem",) + (("video", "video_instagram") if p.get("formato") == "reel" else ()):
        if not p.get(campo):
            continue
        f = p["_pasta"] / str(p.get(campo, ""))
        if f.is_file() and a.get("sha256", {}).get(p[campo]) != hashlib.sha256(f.read_bytes()).hexdigest():
            erros.append(f"auditoria: {p[campo]} mudou depois da auditoria")
    return erros


def validar(p):
    erros = regra_link(p) + regra_marketing(p) + regra_dimensoes(p) + regra_auditoria(p)
    if p.get("formato") not in ("feed", "story", "reel"):
        erros.append("formato inválido")
    for campo in ("imagem",) + (("video",) if p.get("formato") == "reel" else ()):
        if not p.get(campo) or not (p["_pasta"] / p[campo]).exists():
            erros.append(f"arquivo ausente: {campo}")
    m = p.get("musica_instagram")
    if m is not None:
        if p.get("formato") != "reel":
            erros.append("musica_instagram só vale para Reel")
        elif not str(m.get("audio_id", "")).isdigit():
            erros.append("musica_instagram sem audio_id numérico")
        elif not all(1 <= int(m.get(k, d)) <= 100 for k, d in (("audio_volume", 30), ("video_volume", 100))):
            erros.append("musica_instagram com volume fora de 1–100")
        if p.get("video_instagram") and not (p["_pasta"] / p["video_instagram"]).exists():
            erros.append("arquivo ausente: video_instagram")
    if p.get("formato") != "story" and not p.get("legenda"):
        erros.append("legenda ausente")
    return erros


def processar(p, teste):
    arq = ESTADO / f"{p['_chave']}.json"
    est = json.loads(arq.read_text()) if arq.exists() else {}
    rel = p["_pasta"].relative_to(RAIZ).as_posix()
    url = lambda nome: RAW + rel + "/" + urllib.parse.quote(nome)
    erros = validar(p)
    if erros or not p.get("aprovada"):
        perto = abs(agora() - p["_quando"]) <= datetime.timedelta(minutes=20)
        if (teste or perto) and not est.get("bloqueio_avisado"):
            alerta(f"{p['_chave']}: não publicada ({'; '.join(erros) or 'peça não aprovada'})")
            est["bloqueio_avisado"] = True
            if not teste:
                salvar_estado(arq, est)
        return
    if not teste and not link_vendas_ok():
        alerta(f"{p['_chave']}: página de vendas {LINK_VENDAS} fora do ar; publicação adiada para a próxima execução")
        return
    for rede, fn in (("instagram", publicar_ig), ("facebook", publicar_fb)):
        if rede not in p.get("redes", ["instagram", "facebook"]):
            continue
        r = est.setdefault(rede, {})
        if not teste:
            if r.get("publicado") or r.get("permanente") or r.get("perdida"):
                continue  # já publicada (nunca republicar), erro permanente ou fora da janela
            if r.get("rodadas", 0) >= MAX_RODADAS:
                continue
            prox = r.get("proxima_tentativa")
            if prox and agora() < datetime.datetime.fromisoformat(prox):
                continue  # em espera (backoff)
            renovar_lock()
        PERSISTIR[0] = (lambda: None) if teste else (lambda: salvar_estado(arq, est))
        try:
            res = fn(p, url, teste, r)
            r.update(res, publicado=not teste, erro=None)
            if not teste:
                r.update(etapa="publicado", proxima_tentativa=None)
            log("teste_ok" if teste else "publicado", chave=p["_chave"], rede=rede, **res)
        except Exception as e:
            temp = getattr(e, "temporario", True)
            r["erro"] = str(e)[:600]
            if not teste:
                r["rodadas"] = r.get("rodadas", 0) + 1
                if temp:
                    espera = min(BACKOFF_MAX_MIN, BACKOFF_BASE_MIN * 2 ** (r["rodadas"] - 1))
                    r["proxima_tentativa"] = (agora() + datetime.timedelta(minutes=espera)).isoformat(timespec="seconds")
                else:
                    r["permanente"] = True
            log("falha", chave=p["_chave"], rede=rede, erro=r["erro"], rodada=r.get("rodadas", 0),
                classe="transitoria" if temp else "permanente")
            if teste or r["rodadas"] >= MAX_RODADAS or not temp:
                alerta(f"{p['_chave']} / {rede}: {r['erro'][:300]}")
        finally:
            PERSISTIR[0] = lambda: None
        if not teste:
            salvar_estado(arq, est)


def pendentes(teste, base=None):
    t = agora()
    n = 0
    for p in carregar_fila(base):
        arq = ESTADO / f"{p['_chave']}.json"
        est = json.loads(arq.read_text()) if arq.exists() else {}
        redes = p.get("redes", ["instagram", "facebook"])
        feito = all(est.get(r, {}).get("publicado") for r in redes)
        if teste:
            processar(p, True); n += 1
            continue
        if feito or p["_quando"] > t + ANTECEDENCIA:
            continue
        if p["_quando"] < t - ATRASO_MAX:
            # fora da janela: nunca publica atrasado; marca "perdida" e avisa uma única vez
            if p.get("aprovada") and not est.get("atraso_avisado"):
                faltam = [r for r in redes if not est.get(r, {}).get("publicado")]
                for r in faltam:
                    est.setdefault(r, {})["perdida"] = True
                alerta(f"{p['_chave']}: horário {p['hora']} de {p['data']} passou há mais de {int(ATRASO_MAX.total_seconds() // 3600)} h "
                       f"sem publicação em {', '.join(faltam)}; marcada como perdida, não publicada automaticamente")
                log("perdida", chave=p["_chave"], redes=faltam)
                est["atraso_avisado"] = True
                salvar_estado(arq, est)
            continue
        processar(p, False); n += 1
    log("execucao", modo="teste" if teste else "real", pecas=n, alertas=len(ALERTAS))
    return n


def saude():
    me = call("GET", "/me", {"fields": "id,name"})
    perms = {x["permission"] for x in call("GET", "/me/permissions").get("data", []) if x["status"] == "granted"}
    faltam = {"instagram_basic", "instagram_content_publish", "pages_manage_posts", "pages_read_engagement",
              "pages_show_list"} - perms
    perfil = call("GET", f"/{IG_ID}", {"fields": "username,website"})
    ig = perfil.get("username")
    if "planet.meuqi.ia.br" not in (perfil.get("website") or ""):
        alerta(f"link da bio do Instagram aponta para {perfil.get('website')}, e não para a página de vendas {LINK_VENDAS}")
    if not link_vendas_ok():
        alerta(f"página de vendas {LINK_VENDAS} não respondeu")
    cota = call("GET", f"/{IG_ID}/content_publishing_limit", {"fields": "quota_usage,config"}).get("data", [{}])[0]
    token_pagina()
    if faltam:
        alerta(f"token sem permissões: {sorted(faltam)}")
    if ig != "planetia.contato":
        alerta(f"conta do Instagram inesperada: {ig}")
    res = {"usuario": me.get("name"), "instagram": ig, "bio": perfil.get("website"), "cota": cota, "permissoes_faltando": sorted(faltam)}
    log("saude", **res)
    return res


def main():
    a = sys.argv[1:]
    teste = "--teste" in a
    token = None
    if not teste and "--saude" not in a:
        token = adquirir_lock()
        if token is None:
            log("execucao_ignorada", motivo="outra execução em andamento (trava ativa)")
            print("outra execução do publicador está em andamento (trava ativa); nada a fazer")
            return 0
    try:
        if "--saude" in a:
            print(json.dumps(saude(), ensure_ascii=False))
        elif "--item" in a:
            caminho = a[a.index("--item") + 1]
            p = next(x for x in carregar_fila() if x["_chave"] == caminho or str(x["_pasta"]).endswith(caminho))
            processar(p, teste)
        else:
            base = RAIZ / a[a.index("--dir") + 1] if "--dir" in a else None
            print(f"peças processadas: {pendentes(teste, base)}")
    except Exception as e:
        alerta(f"execução falhou: {str(e)[:400]}")
    finally:
        if token:
            liberar_lock(token)
    for m in ALERTAS:
        print("ALERTA:", m)
    return 1 if ALERTAS else 0


if __name__ == "__main__":
    sys.exit(main())
