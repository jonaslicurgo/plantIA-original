#!/usr/bin/env python3
"""Relatório do publicador (somente leitura, não chama a Meta).

Uso:
  python3 publicador/relatorio.py                 dia de hoje
  python3 publicador/relatorio.py --dia 2026-12-19
  python3 publicador/relatorio.py --semana        últimos 7 dias
  python3 publicador/relatorio.py --mes 2026-12   mês inteiro

Mostra o que foi publicado (por rede, com link), falhas, alertas, peças aguardando aprovação,
peças vencidas e não publicadas, e a programação seguinte. Usa só registros/ e fila/.
"""
import argparse, collections, datetime, json, pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import monitor
from zoneinfo import ZoneInfo

RAIZ = pathlib.Path(__file__).resolve().parent
TZ = ZoneInfo("America/Sao_Paulo")
REDES = ("instagram", "facebook")


def eventos():
    for arq in sorted((RAIZ / "registros").glob("*.jsonl")):
        for linha in arq.read_text().splitlines():
            if linha.strip():
                try:
                    yield json.loads(linha)
                except json.JSONDecodeError:
                    pass


def pecas():
    for p in sorted((RAIZ / "fila").glob("*/*/peca.json")):
        try:
            d = json.loads(p.read_text())
        except json.JSONDecodeError:
            continue
        d["_chave"] = f"{p.parent.parent.name}_{p.parent.name}"
        try:
            d["_quando"] = datetime.datetime.fromisoformat(f"{d['data']}T{d['hora']}").replace(tzinfo=TZ)
        except (KeyError, ValueError):
            continue
        yield d


def periodo(args, hoje):
    if args.mes:
        ini = datetime.date.fromisoformat(args.mes + "-01")
        fim = (ini.replace(day=28) + datetime.timedelta(days=4)).replace(day=1) - datetime.timedelta(days=1)
        return ini, fim, f"Mês {args.mes}"
    if args.semana:
        return hoje - datetime.timedelta(days=6), hoje, f"Semana {hoje - datetime.timedelta(days=6)} a {hoje}"
    dia = datetime.date.fromisoformat(args.dia) if args.dia else hoje
    return dia, dia, f"Dia {dia}"


def relatorio(ini, fim, titulo, agora):
    dentro = lambda iso: ini <= datetime.datetime.fromisoformat(iso).astimezone(TZ).date() <= fim
    ev = [e for e in eventos() if dentro(e["em"])]
    publicados = [e for e in ev if e["evento"] == "publicado"]
    falhas = [e for e in ev if e["evento"] == "falha"]
    alertas = [e for e in ev if e["evento"] == "alerta"]
    execucoes = [e for e in ev if e["evento"] == "execucao" and e.get("modo") == "real"]
    feitas = {(e["chave"], e["rede"]) for e in eventos() if e["evento"] == "publicado"}
    fila = [p for p in pecas() if ini <= p["_quando"].date() <= fim]

    linhas = [f"# Relatório do publicador — {titulo}", "",
              f"Gerado em {agora:%d/%m/%Y %H:%M} (Brasília). Fonte: registros e fila do publicador.", ""]
    por_rede = collections.Counter(e["rede"] for e in publicados)
    previstas = sum(len(p.get("redes", REDES)) for p in fila if p["_quando"] <= agora)
    linhas += ["## Resumo", "",
               f"- Peças programadas no período: **{len(fila)}** ({sum(1 for p in fila if p.get('aprovada'))} aprovadas)",
               f"- Publicações realizadas: **{len(publicados)}** (" + ", ".join(f"{r}: {por_rede.get(r, 0)}" for r in REDES) + ")",
               f"- Publicações devidas até agora (peças vencidas × redes): {previstas}",
               f"- Execuções reais do publicador: {len(execucoes)}",
               f"- Falhas: {len(falhas)} · Alertas: {len(alertas)}", ""]

    vencidas, aguardando, futuras = [], [], []
    for p in fila:
        faltam = [r for r in p.get("redes", REDES) if (p["_chave"], r) not in feitas]
        if not faltam:
            continue
        if not p.get("aprovada"):
            aguardando.append((p, faltam))
        elif p["_quando"] <= agora:
            vencidas.append((p, faltam))
        else:
            futuras.append((p, faltam))

    linhas += ["## Publicado", ""]
    if publicados:
        linhas += ["| Quando | Peça | Rede | Link |", "|---|---|---|---|"]
        for e in publicados:
            q = datetime.datetime.fromisoformat(e["em"]).astimezone(TZ)
            link = e.get("permalink") or e.get("id", "")
            if link.startswith("/"):
                link = "https://www.facebook.com" + link
            linhas.append(f"| {q:%d/%m %H:%M} | {e['chave']} | {e['rede']} | {link} |")
    else:
        linhas.append("Nada publicado no período.")
    linhas.append("")

    def bloco(titulo_b, itens, vazio):
        linhas.extend([f"## {titulo_b}", ""])
        if not itens:
            linhas.extend([vazio, ""])
            return
        for p, faltam in itens:
            linhas.append(f"- {p['_quando']:%d/%m %H:%M} · {p.get('formato')} · {p.get('titulo', p['_chave'])} — falta: {', '.join(faltam)}")
        linhas.append("")

    bloco("Pendências: vencidas e não publicadas", vencidas, "Nenhuma.")
    bloco("Aguardando aprovação do proprietário", aguardando, "Nenhuma.")
    bloco("Próximas no período", futuras, "Nenhuma.")

    retomadas = [e for e in ev if e["evento"] == "retomada"]
    perdidas = [e for e in ev if e["evento"] == "perdida"]
    ignoradas = [e for e in ev if e["evento"] == "execucao_ignorada"]
    linhas += ["## Monitoramento", "",
               f"- Retomadas de container/vídeo sem recriar: {len(retomadas)} · Peças perdidas: {len(perdidas)} · "
               f"Execuções ignoradas por trava ativa: {len(ignoradas)}"]
    prob = monitor.verificar(RAIZ, agora)
    linhas += [f"- Verificação de saúde agora: {'OK' if not prob else str(len(prob)) + ' problema(s)'}"]
    linhas += [f"  - [{x['tipo']}] {x['chave'] or '-'} / {x['rede'] or '-'}: {x['detalhe'][:160]}" for x in prob] + [""]

    linhas += ["## Falhas e alertas", ""]
    if not (falhas or alertas):
        linhas.append("Nenhum.")
    for e in falhas:
        linhas.append(f"- FALHA {e['em'][:16]} {e.get('chave')} / {e.get('rede')}: {str(e.get('erro'))[:200]}")
    for e in alertas:
        linhas.append(f"- ALERTA {e['em'][:16]}: {str(e.get('mensagem'))[:240]}")
    linhas.append("")
    return "\n".join(linhas)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--dia")
    ap.add_argument("--semana", action="store_true")
    ap.add_argument("--mes")
    args = ap.parse_args(argv)
    agora = datetime.datetime.now(TZ)
    print(relatorio(*periodo(args, agora.date()), agora))


if __name__ == "__main__":
    main(sys.argv[1:])
