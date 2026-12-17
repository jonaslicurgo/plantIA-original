"""Agente de estratégia editorial: monta o calendário do dia (até 10 conteúdos) sem repetir material."""

from __future__ import annotations

import hashlib
from datetime import datetime, timedelta

from .armazenamento import iso
from .config import BRASILIA, GRADE_MODERADA, GRADE_PADRAO

# Ângulos possíveis por formato, em ordem de preferência.
ANGULOS = {
    "feed": ("curiosidade", "cuidado", "app"),
    "carrossel": ("ficha", "seguranca", "app"),  # app no carrossel = "como funciona" (identificação por foto)
    "reels": ("curiosidade", "cuidado", "app"),
    "stories": ("curiosidade", "cuidado", "seguranca", "app"),
}
# Frequência moderada: poucos posts por dia, então a divulgação (como funciona / app) vem primeiro quando o
# intervalo mínimo permite; nos demais dias valem os educativos. Resultado: ~1 em 4 posts é divulgação.
ANGULOS_MODERADA = {**ANGULOS, "carrossel": ("app", "ficha", "seguranca"),
                    "stories": ("app", "curiosidade", "cuidado", "seguranca")}
# Ângulos que exigem foto licenciada da espécie (imagem principal do post).
EXIGE_FOTO = {("feed", "curiosidade"), ("feed", "cuidado"), ("reels", "curiosidade"), ("reels", "cuidado")}
INTERVALO_APP_DIAS = 3  # conteúdo institucional do app no máximo a cada 3 dias por formato
INTERVALO_APP_FORMATO = {"carrossel": 7}  # o "como funciona" é sempre o mesmo: no máximo 1 por semana


def chave_unica(formato, angulo, especie_id, campos):
    base = f"{formato}|{angulo}|{especie_id or '-'}|{','.join(sorted(campos))}"
    return hashlib.sha256(base.encode()).hexdigest()[:24]


def _normal(texto):
    return " ".join(texto.lower().split())


def _fatos_para(angulo, especie, usados, textos_usados=frozenset()):
    """Escolhe fatos inéditos: campo não usado para a espécie e frase não usada em nenhuma espécie no período."""
    def livres(grupo):
        # Só frases completas: listas soltas de nomes (ex.: patógenos) não viram post sem contexto.
        return [f for f in especie.fatos_do_grupo(grupo)
                if (especie.id, f.campo) not in usados and _normal(f.texto) not in textos_usados
                and f.texto.rstrip().endswith((".", "!", "?"))]
    if angulo == "curiosidade":
        fatos = livres("curiosidade")[:1]
        return fatos if fatos else []
    if angulo == "cuidado":
        fatos = livres("cuidado")[:2]
        return fatos if fatos else []
    if angulo == "seguranca":
        fatos = livres("seguranca")[:3]
        return fatos if len(fatos) >= 2 else []
    if angulo == "ficha":
        ident = [f for f in especie.fatos_do_grupo("identidade") if f.campo == "family"][:1] or [
            f for f in especie.fatos_do_grupo("identidade")
            if f.campo == "common_name" and _normal(f.texto) != _normal(especie.nome_popular)][:1]
        resto = (livres("curiosidade")[:2] + livres("cuidado")[:1])
        if len(resto) < 2:
            return []
        # Espécie com registro de toxicidade: a ficha sempre leva o alerta (com aviso de emergência).
        alerta = [f for f in especie.fatos_do_grupo("seguranca") if f.campo in {"animal_toxicity", "human_toxicity", "toxic"}][:1]
        return ident + resto + alerta
    return []


def pesos_por_formato(metricas):
    """Taxa média de interação por formato (interações / alcance ou visualizações)."""
    soma, n = {}, {}
    for m in metricas:
        d = m["dados"]
        base = d.get("reach") or d.get("views") or d.get("impressions") or 0
        if not base:
            continue
        inter = d.get("total_interactions")
        if inter is None:
            inter = sum(d.get(k, 0) or 0 for k in ("likes", "comments", "saved", "shares", "reactions"))
        soma[m["formato"]] = soma.get(m["formato"], 0) + inter / base
        n[m["formato"]] = n.get(m["formato"], 0) + 1
    return {f: (soma[f] / n[f], n[f]) for f in soma}


def grade_base(dia, nome="completa"):
    """Grade do dia: 'moderada' (2 a 3 por dia, varia com o dia da semana) ou 'completa' (até 10)."""
    if nome == "moderada":
        return list(GRADE_MODERADA[dia.weekday()])
    return list(GRADE_PADRAO)


def grade_do_dia(maximo, metricas, base=None):
    """Aplica o teto diário e corta horários do formato com desempenho fraco (>= 5 amostras e < 50% da média)."""
    grade = list(GRADE_PADRAO if base is None else base)
    pesos = pesos_por_formato(metricas)
    validos = {f: t for f, (t, amostras) in pesos.items() if amostras >= 5}
    if len(validos) >= 2:
        media = sum(validos.values()) / len(validos)
        for formato, taxa in sorted(validos.items(), key=lambda kv: kv[1]):
            slots = [g for g in grade if g[1] == formato]
            if taxa < media * 0.5 and len(slots) > 1:
                grade.remove(slots[-1])
    if len(grade) > maximo:
        # Mantém a variedade: corta primeiro o formato mais frequente.
        while len(grade) > maximo:
            contagem = {}
            for _, f in grade:
                contagem[f] = contagem.get(f, 0) + 1
            mais = max(contagem, key=lambda f: (contagem[f], f))
            ultimo = [g for g in grade if g[1] == mais][-1]
            grade.remove(ultimo)
    return grade


def planejar_dia(dia, especies, historico, metricas=(), maximo=10, dias_sem_repetir=45, grade="completa"):
    """Gera a lista de conteúdos planejados para `dia` (date). `historico` = conteúdos já existentes."""
    limite = (datetime.combine(dia, datetime.min.time()) - timedelta(days=dias_sem_repetir)).date().isoformat()
    # Rejeitados também contam: o mesmo material reprovado não volta no dia seguinte.
    recentes = [c for c in historico if c["data"] >= limite]
    chaves = {c["chave_unica"] for c in recentes}
    usados = {(c["especie_id"], campo) for c in recentes for campo in (c.get("brief") or {}).get("campos", [])}
    textos_usados = {_normal(t) for c in recentes for t in (c.get("brief") or {}).get("fatos_texto", [])}
    app_recente = {}
    for c in recentes:  # o intervalo vale também para tentativas reprovadas
        if c["angulo"] == "app":
            app_recente[c["formato"]] = max(app_recente.get(c["formato"], ""), c["data"])
    do_dia = [c for c in historico if c["data"] == dia.isoformat()]
    especies_hoje = {c["especie_id"] for c in do_dia if c["especie_id"]}
    horarios_ocupados = {c["horario"] for c in do_dia}
    plano = []
    ultimo_uso = {}
    for c in recentes:  # espécie usada há mais tempo (ou nunca) vem primeiro: variedade ao longo da semana
        if c["especie_id"]:
            ultimo_uso[c["especie_id"]] = max(ultimo_uso.get(c["especie_id"], ""), c["data"])
    ordem = sorted(especies, key=lambda e: (ultimo_uso.get(e.id, ""),
                                            hashlib.sha256(f"{dia}|{e.id}".encode()).hexdigest()))
    for hora, formato in grade_do_dia(maximo - len(do_dia), metricas, grade_base(dia, grade)):
        h, m = map(int, hora.split(":"))
        momento = datetime(dia.year, dia.month, dia.day, h, m, tzinfo=BRASILIA)
        if iso(momento) in horarios_ocupados:
            continue
        escolhido = None
        angulos = (ANGULOS_MODERADA if grade == "moderada" else ANGULOS)[formato]
        if grade == "moderada" and formato in {"feed", "reels"} and dia.toordinal() % 2:
            angulos = ("cuidado", "curiosidade", *[a for a in angulos if a not in {"cuidado", "curiosidade"}])
        for angulo in angulos:
            if angulo == "app":
                ultimo = app_recente.get(formato)
                intervalo = INTERVALO_APP_FORMATO.get(formato, INTERVALO_APP_DIAS)
                if ultimo and ultimo > (dia - timedelta(days=intervalo)).isoformat():
                    continue
                if any(p["angulo"] == "app" for p in plano):
                    continue
                chave = chave_unica(formato, angulo, None, [dia.isoformat()])
                escolhido = {"angulo": "app", "especie": None, "fatos": [], "chave": chave}
                break
            for especie in ordem:
                if especie.id in especies_hoje:
                    continue
                if (formato, angulo) in EXIGE_FOTO and not especie.tem_foto:
                    continue
                fatos = _fatos_para(angulo, especie, usados, textos_usados)
                if not fatos:
                    continue
                chave = chave_unica(formato, angulo, especie.id, [f.campo for f in fatos])
                if chave in chaves:
                    continue
                escolhido = {"angulo": angulo, "especie": especie, "fatos": fatos, "chave": chave}
                break
            if escolhido:
                break
        if not escolhido:
            continue  # sem material inédito e de qualidade para este horário: o horário fica vazio
        if escolhido["especie"]:
            especies_hoje.add(escolhido["especie"].id)
            usados.update((escolhido["especie"].id, f.campo) for f in escolhido["fatos"])
            textos_usados.update(_normal(f.texto) for f in escolhido["fatos"])
        else:
            app_recente[formato] = dia.isoformat()
        chaves.add(escolhido["chave"])
        cid = f"{dia.strftime('%Y%m%d')}-{hora.replace(':', '')}-{formato}"
        plano.append({"id": cid, "data": dia.isoformat(), "horario": iso(momento), "formato": formato,
                      **escolhido})
    return plano
