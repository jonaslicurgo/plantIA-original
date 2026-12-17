"""Painel HTML estático: calendário, fila, métricas, estado do token e modo de operação."""

from __future__ import annotations

import html
from collections import defaultdict
from .armazenamento import de_iso
from .config import BRASILIA

CORES = {"publicado": "#3ddc84", "concluido": "#3ddc84", "aprovado": "#7cc4ff", "revisado": "#ffd166",
         "pendente": "#7cc4ff", "repetir": "#ffb347", "processando": "#ffb347", "incerto": "#ff8c66",
         "falhou": "#ff6b6b", "bloqueado": "#ff6b6b", "rejeitado": "#8a948e", "revisao_humana": "#ff8c66"}


def _e(texto):
    return html.escape(str(texto if texto is not None else ""))


def gerar(armazenamento, config, destino):
    conteudos = armazenamento.conteudos()
    pubs = armazenamento.publicacoes()
    por_conteudo = defaultdict(list)
    for p in pubs:
        por_conteudo[p["conteudo_id"]].append(p)
    dias = defaultdict(list)
    for c in conteudos:
        dias[c["data"]].append(c)
    tokens = {r: armazenamento.ler_estado(f"token:{r}") or {} for r in ("instagram", "facebook")}
    verificacao = armazenamento.ler_estado("verificacao") or {}
    ativacao = armazenamento.ler_estado("ativacao")
    pesos = armazenamento.ler_estado("pesos") or {}
    modo = {"simulacao": "SIMULAÇÃO — nada é enviado à Meta", "rascunho": "RASCUNHO — aguardando aprovação",
            "publicacao": "PUBLICAÇÃO REAL" + ("" if ativacao and not ativacao.get("revogada") else " (NÃO autorizada)")}[config.modo]

    linhas = []
    for dia in sorted(dias)[-14:]:
        cartoes = []
        for c in dias[dia]:
            hora = de_iso(c["horario"]).astimezone(BRASILIA).strftime("%H:%M")
            redes = " ".join(f'<span class="tag" style="background:{CORES.get(p["status"], "#ccc")}">'
                             f'{_e(p["rede"].capitalize())}: {_e(p["status"])}</span>' for p in por_conteudo[c["id"]])
            motivos = "".join(f"<li>{_e(m)}</li>" for m in (c.get("motivos") or []))
            cartoes.append(
                f'<div class="card"><b>{hora}</b> · {_e(c["formato"])} · {_e(c["angulo"])}'
                f'<span class="tag" style="background:{CORES.get(c["status"], "#ccc")}">{_e(c["status"])}</span>'
                f'<div class="sp">{_e(c["especie_id"] or "institucional")} · nota {_e(c["qualidade"])}</div>'
                f'<div>{redes}</div><details><summary>legenda</summary><pre>{_e(c["legenda_ig"])}</pre></details>'
                f'{"<ul>" + motivos + "</ul>" if motivos else ""}</div>')
        linhas.append(f'<section><h3>{_e(dia)} <small>({len(dias[dia])} conteúdos)</small></h3>'
                      f'<div class="grid">{"".join(cartoes)}</div></section>')
    contagem = defaultdict(int)
    for p in pubs:
        contagem[p["status"]] += 1
    metricas = "".join(f"<tr><td>{_e(f)}</td><td>{v['taxa']:.2%}</td><td>{v['amostras']}</td></tr>"
                       for f, v in sorted(pesos.items()))
    itens_verif = "".join(
        f"<li><b>{_e(rede.capitalize())}</b> {'✔' if i['ok'] else '✘'} {_e(i['item'])} <small>{_e(i['detalhe'])}</small></li>"
        for rede in ("instagram", "facebook") for i in verificacao.get(rede, []))
    redes_ativas = ", ".join(config.redes)
    linhas_token = "".join(
        f"<li><b>{_e(r.capitalize())}</b>: {'INVÁLIDO' if t.get('invalido') else ('válido' if t.get('valido') else 'não verificado')}"
        f" · expira: {_e(t.get('expira_em', '—'))}</li>" for r, t in tokens.items())
    pagina = f"""<!DOCTYPE html><html lang="pt-BR"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>PLANET-IA · Marketing orgânico</title>
<style>body{{font-family:system-ui,sans-serif;background:#0f1613;color:#eaf2ec;margin:0;padding:16px}}
h1{{color:#3ddc84;font-size:1.4rem}}.modo{{background:#173c2c;border:1px solid #3ddc84;padding:10px;border-radius:10px}}
.grid{{display:grid;grid-template-columns:repeat(auto-fill,minmax(260px,1fr));gap:10px}}
.card{{background:#18211d;border-radius:10px;padding:10px;font-size:.85rem;overflow-wrap:anywhere}}
.tag{{color:#0f1613;border-radius:6px;padding:1px 6px;margin:2px;font-size:.72rem;display:inline-block}}
.sp{{color:#a7b4ac}}pre{{white-space:pre-wrap;font-size:.75rem}}table{{border-collapse:collapse}}
td,th{{border:1px solid #2c3a33;padding:4px 8px}}small{{color:#a7b4ac}}</style></head><body>
<h1>PLANET-IA · Marketing orgânico (Instagram @planetia.contato + Página Planet-ia)</h1>
<p class="modo"><b>Modo:</b> {_e(modo)}</p>
<h2>Fila</h2><p>{" · ".join(f"{_e(k)}: {v}" for k, v in sorted(contagem.items())) or "vazia"}</p>
<p><b>Redes ativas:</b> {_e(redes_ativas)} (o Facebook só entra quando autorizado)</p>
<h2>Tokens (separados por rede)</h2><ul>{linhas_token}</ul>
<h2>Verificação</h2><ul>{itens_verif or "<li>verificação não executada</li>"}</ul>
<h2>Desempenho por formato (taxa de interação)</h2>
<table><tr><th>formato</th><th>taxa</th><th>amostras</th></tr>{metricas or "<tr><td colspan=3>sem métricas</td></tr>"}</table>
<h2>Calendário</h2>{"".join(linhas) or "<p>sem conteúdos</p>"}
</body></html>"""
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text(pagina, encoding="utf-8")
    return destino
