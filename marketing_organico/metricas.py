"""Agente de análise de métricas: coleta insights pelas APIs oficiais e alimenta o planejamento."""

from __future__ import annotations

import os
from datetime import timedelta

from .armazenamento import de_iso, iso
from .estrategia import pesos_por_formato
from .meta_api import ErroMeta

# Nomes de métricas mudam entre versões da Graph API: ficam configuráveis.
IG_PADRAO = "views,reach,likes,comments,saved,shares,total_interactions"
IG_STORIES = "views,reach,shares,total_interactions"
# Alcance e impressões de posts da Página foram descontinuados pela Meta em 2026; ficam só cliques e reações.
FB_PADRAO = "post_clicks,post_reactions_by_type_total"


def _lista(nome, padrao):
    return [m.strip() for m in os.getenv(nome, padrao).split(",") if m.strip()]


def coletar(cliente, armazenamento, relogio, idade_minima_h=24, idade_maxima_d=7):
    """Coleta métricas das publicações com 24 h a 7 dias. Métrica indisponível não derruba a coleta."""
    agora = relogio()
    alvo = armazenamento.publicacoes("status='publicado' AND midia_id IS NOT NULL AND midia_id NOT LIKE 'container:%'")
    resumo = {"coletadas": 0, "erros": []}
    for pub in alvo:
        idade = agora - de_iso(pub["atualizado_em"])
        formato = armazenamento.conteudo(pub["conteudo_id"])["formato"]
        if formato == "stories":
            # Insights de Stories só existem enquanto o Story está no ar (24 h).
            if not timedelta(hours=1) <= idade <= timedelta(hours=23):
                continue
        elif idade < timedelta(hours=idade_minima_h) or idade > timedelta(days=idade_maxima_d):
            continue
        try:
            if pub["rede"] == "instagram":
                nomes = _lista("PLANET_MKT_IG_METRICAS_STORIES", IG_STORIES) if formato == "stories" else \
                    _lista("PLANET_MKT_IG_METRICAS", IG_PADRAO)
                dados = cliente.ig_insights(pub["midia_id"], nomes)
            else:
                if formato == "stories":
                    continue
                dados = cliente.fb_insights(pub["midia_id"], _lista("PLANET_MKT_FB_METRICAS", FB_PADRAO))
        except ErroMeta as e:
            if e.tipo in {"token", "permissao"}:
                resumo["erros"].append(f"{e.tipo}: coleta interrompida")
                break
            resumo["erros"].append(f"{pub['rede']} {pub['id']}: {e.tipo}")
            continue
        armazenamento.gravar_metricas(pub["id"], {k: v for k, v in dados.items() if isinstance(v, (int, float))})
        resumo["coletadas"] += 1
    armazenamento.gravar_estado("pesos", {f: {"taxa": round(t, 4), "amostras": n}
                                          for f, (t, n) in pesos_por_formato(armazenamento.metricas_recentes()).items()})
    armazenamento.auditar("metricas", "coleta", "", resumo)
    resumo["quando"] = iso(agora)
    return resumo


def relatorio(armazenamento):
    """Relatório de desempenho por rede e formato (última medição de cada publicação) com recomendação de ritmo."""
    from .estrategia import pesos_por_formato
    grupos = {}
    for m in armazenamento.metricas_recentes():
        g = grupos.setdefault((m["rede"], m["formato"]), {"publicacoes": 0, "alcance": 0, "interacoes": 0})
        d = m["dados"]
        g["publicacoes"] += 1
        g["alcance"] += d.get("reach") or d.get("views") or d.get("impressions") or 0
        inter = d.get("total_interactions")
        if inter is None:
            inter = sum(d.get(k, 0) or 0 for k in ("likes", "comments", "saved", "shares", "reactions"))
        g["interacoes"] += inter
    linhas = []
    for (rede, formato), g in sorted(grupos.items()):
        taxa = g["interacoes"] / g["alcance"] if g["alcance"] else None
        linhas.append({"rede": rede, "formato": formato, **g, "taxa_interacao": round(taxa, 4) if taxa is not None else None})
    pesos = pesos_por_formato(armazenamento.metricas_recentes())
    amostras = sum(n for _t, n in pesos.values())
    if amostras < 20:
        recomendacao = "manter a frequência moderada: menos de 20 medições ainda"
    else:
        recomendacao = "dados suficientes: a grade já corta sozinha o formato com desempenho fraco"
    return {"por_rede_e_formato": linhas, "medicoes": amostras, "recomendacao": recomendacao}
