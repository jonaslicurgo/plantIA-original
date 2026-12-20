#!/usr/bin/env python3
"""Monitor de saúde do publicador (somente leitura; não chama a Meta nem publica nada).

Uso:
  python3 publicador/monitor.py --verificar          lista problemas; sai com código 1 se houver algum
  python3 publicador/monitor.py --verificar --json   mesma verificação em JSON

Problemas detectados:
  atrasada        peça aprovada, vencida (> TOLERANCIA) e ainda dentro da janela, sem publicação em alguma rede
  perdida         peça fora da janela (ATRASO_MAX) sem publicação: não é publicada atrasada, exige decisão humana
  falha           rede com erro (transitório em espera de nova tentativa, ou esgotado)
  permanente      erro permanente: não será repetido
  travada         etapa "em andamento" (container/vídeo criado) sem avanço há mais de TRAVADA_MIN minutos
  duplicidade     duas ids diferentes publicadas para a mesma peça/rede nos registros
  trava_velha     arquivo de trava de execução expirado (execução interrompida)

Alertas automáticos (--alertas = --verificar + fila + links; faz requisições HEAD/GET públicas, sem token):
  fila_vazia      nenhum dia seguinte programado, ou dia com menos de FILA_MIN peças aprovadas nas próximas FILA_HORAS
  nao_aprovada    peça das próximas FILA_HORAS ainda com "aprovada": false
  link_quebrado   imagem/vídeo da peça (endereço público usado pela Meta), página de vendas ou link da legenda sem resposta 2xx/3xx
"""
import datetime, json, pathlib, re, sys, urllib.error, urllib.request
from zoneinfo import ZoneInfo

RAIZ = pathlib.Path(__file__).resolve().parent
TZ = ZoneInfo("America/Sao_Paulo")
REDES = ("instagram", "facebook")
TOLERANCIA = datetime.timedelta(minutes=40)   # duas execuções (hh:28 / hh:58) + folga
ATRASO_MAX = datetime.timedelta(hours=6)      # espelha publicar.ATRASO_MAX
TRAVADA = datetime.timedelta(minutes=45)
LOCK_EXPIRA = datetime.timedelta(minutes=30)
FILA_HORAS = 48
FILA_MIN = 10                                 # meta diária da regra de marketing (10 conteúdos por dia)
RAW = "https://raw.githubusercontent.com/jonaslicurgo/plantIA-original/publicador/publicador/"
LINK_VENDAS = "https://planet.meuqi.ia.br"


def _ler(arq):
    try:
        return json.loads(arq.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _hora(iso):
    try:
        d = datetime.datetime.fromisoformat(iso)
        return d if d.tzinfo else d.replace(tzinfo=TZ)
    except (TypeError, ValueError):
        return None


def duplicidades(raiz=RAIZ):
    """Mapa (chave, rede) -> ids distintas publicadas segundo registros/ e estado/."""
    ids = {}
    for arq in sorted((raiz / "registros").glob("*.jsonl")):
        for linha in arq.read_text(encoding="utf-8").splitlines():
            try:
                e = json.loads(linha)
            except ValueError:
                continue
            if e.get("evento") == "publicado" and e.get("id"):
                ids.setdefault((e["chave"], e["rede"]), set()).add(str(e["id"]))
    for arq in (raiz / "estado").glob("*.json"):
        est = _ler(arq) or {}
        for rede in REDES:
            r = est.get(rede) or {}
            if r.get("publicado") and r.get("id"):
                ids.setdefault((arq.stem, rede), set()).add(str(r["id"]))
    return {k: sorted(v) for k, v in ids.items() if len(v) > 1}


def verificar(raiz=RAIZ, agora=None):
    """Devolve a lista de problemas [{tipo, chave, rede, detalhe}]."""
    agora = agora or datetime.datetime.now(TZ)
    problemas = []
    add = lambda tipo, chave, rede, detalhe: problemas.append({"tipo": tipo, "chave": chave, "rede": rede, "detalhe": detalhe})
    for arq in sorted((raiz / "fila").glob("*/*/peca.json")):
        p = _ler(arq)
        if not p:
            continue
        chave = f"{arq.parent.parent.name}_{arq.parent.name}"
        try:
            quando = datetime.datetime.fromisoformat(f"{p['data']}T{p['hora']}").replace(tzinfo=TZ)
        except (KeyError, ValueError):
            add("falha", chave, None, "peca.json com data/hora inválidas")
            continue
        est = _ler(raiz / "estado" / f"{chave}.json") or {}
        for rede in p.get("redes", list(REDES)):
            r = est.get(rede) or {}
            if r.get("publicado"):
                continue
            if r.get("perdida"):
                add("perdida", chave, rede, "fora da janela de publicação; não será publicada atrasada")
            elif r.get("permanente"):
                add("permanente", chave, rede, str(r.get("erro"))[:200])
            elif p.get("aprovada") and quando + TOLERANCIA < agora:
                if quando + ATRASO_MAX < agora:
                    add("perdida", chave, rede, "fora da janela sem publicação (ainda não marcada pelo publicador)")
                elif r.get("erro"):
                    add("falha", chave, rede, f"rodada {r.get('rodadas', 0)}: {str(r['erro'])[:200]}")
                else:
                    add("atrasada", chave, rede, f"vencida há {int((agora - quando).total_seconds() // 60)} min")
            elif r.get("erro") and r.get("rodadas", 0) >= 1 and p.get("aprovada") and quando <= agora:
                add("falha", chave, rede, f"rodada {r.get('rodadas', 0)}: {str(r['erro'])[:200]}")
            if r.get("etapa") in ("container_criado", "publicando", "reel_iniciado", "reel_finalizando", "reel_finalizado"):
                ult = _hora(est.get("atualizado_em"))
                if ult and agora - ult > TRAVADA:
                    add("travada", chave, rede, f"etapa '{r['etapa']}' sem avanço desde {ult:%d/%m %H:%M}")
    for (chave, rede), ids in duplicidades(raiz).items():
        add("duplicidade", chave, rede, "ids distintas: " + ", ".join(ids))
    lock = raiz / "estado" / "publicador.lock"
    if lock.exists():
        try:  # horário gravado dentro da trava (o mtime muda a cada clone do git)
            d = json.loads(lock.read_text())
            idade = (agora - datetime.datetime.fromisoformat(d.get("renovado") or d["desde"])).total_seconds()
        except (ValueError, KeyError, TypeError):
            idade = agora.timestamp() - lock.stat().st_mtime
        if idade > LOCK_EXPIRA.total_seconds():
            add("trava_velha", None, None, f"trava de execução há {int(idade // 60)} min (execução interrompida)")
    return problemas


def _pecas(raiz):
    for pj in sorted((raiz / "fila").glob("*/*/peca.json")):
        p = _ler(pj)
        if not p:
            continue
        try:
            quando = datetime.datetime.fromisoformat(f"{p['data']}T{p['hora']}").replace(tzinfo=TZ)
        except (KeyError, ValueError):
            continue
        yield pj.parent, p, quando


def checar_url(url, timeout=15):
    """True se o endereço responde 2xx/3xx. HEAD primeiro; alguns servidores só aceitam GET."""
    for metodo in ("HEAD", "GET"):
        try:
            req = urllib.request.Request(url, method=metodo, headers={"User-Agent": "planetia-monitor/1.0", "Range": "bytes=0-0"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return 200 <= r.status < 400
        except urllib.error.HTTPError as e:
            if metodo == "GET" or e.code not in (403, 405, 501):
                return 200 <= e.code < 400 or e.code == 416
        except (urllib.error.URLError, OSError, ValueError):
            if metodo == "GET":
                return False
    return False


def alertas(raiz=RAIZ, agora=None, checar=checar_url):
    """Fila vazia/curta, peças não aprovadas e links quebrados nas próximas FILA_HORAS."""
    agora = agora or datetime.datetime.now(TZ)
    fim = agora + datetime.timedelta(hours=FILA_HORAS)
    problemas = []
    add = lambda tipo, chave, detalhe: problemas.append({"tipo": tipo, "chave": chave, "rede": None, "detalhe": detalhe})
    proximas = [(d, p, q) for d, p, q in _pecas(raiz) if agora <= q <= fim]
    por_dia = {}
    for d, p, q in proximas:
        por_dia.setdefault(q.date(), []).append(p)
        if not p.get("aprovada"):
            add("nao_aprovada", f"{p['data']}_{d.name}", f"programada para {q:%d/%m %H:%M} e ainda não aprovada")
    amanha = (agora + datetime.timedelta(days=1)).date()
    if not por_dia.get(amanha):
        add("fila_vazia", None, f"nenhuma peça programada para {amanha:%d/%m}: produzir e programar o conteúdo do dia")
    dia_todo = {}  # conta o dia inteiro (não só o trecho dentro da janela de FILA_HORAS)
    for d, p, q in _pecas(raiz):
        if q.date() in por_dia:
            dia_todo.setdefault(q.date(), []).append(p)
    for dia, ps in sorted(dia_todo.items()):
        aprovadas = sum(1 for p in ps if p.get("aprovada"))
        if dia != agora.date() and aprovadas < FILA_MIN:
            add("fila_vazia", None, f"{dia:%d/%m}: {aprovadas} peça(s) aprovada(s), abaixo da meta de {FILA_MIN}")
    vistos = {}
    def link(url, chave, o_que):
        if url not in vistos:
            vistos[url] = checar(url)
        if not vistos[url]:
            add("link_quebrado", chave, f"{o_que} sem resposta: {url}")
    link(LINK_VENDAS, None, "página de vendas")
    for d, p, q in proximas:
        chave = f"{p['data']}_{d.name}"
        for campo in ("imagem", "video"):
            if p.get(campo):
                if not (d / p[campo]).exists():
                    add("link_quebrado", chave, f"arquivo {p[campo]} não existe na fila")
                link(RAW + d.relative_to(raiz).as_posix() + "/" + p[campo], chave, campo)
        for leg in (p.get("legenda"), p.get("legenda_facebook")):
            for u in re.findall(r"https?://[^\s)\]]+", leg or ""):
                link(u.rstrip(".,!"), chave, "link da legenda")
    return problemas


def formatar(problemas):
    if not problemas:
        return "OK: nenhum problema (nada atrasado, travado, perdido ou duplicado)."
    linhas = [f"{len(problemas)} problema(s):"]
    for x in problemas:
        linhas.append(f"- [{x['tipo']}] {x['chave'] or '-'} / {x['rede'] or '-'}: {x['detalhe']}")
    return "\n".join(linhas)


def main(argv=None):
    a = argv if argv is not None else sys.argv[1:]
    if "--verificar" not in a and "--alertas" not in a:
        print(__doc__)
        return 2
    problemas = verificar()
    if "--alertas" in a:
        problemas += alertas()
    print(json.dumps(problemas, ensure_ascii=False, indent=1) if "--json" in a else formatar(problemas))
    return 1 if problemas else 0


if __name__ == "__main__":
    sys.exit(main())
