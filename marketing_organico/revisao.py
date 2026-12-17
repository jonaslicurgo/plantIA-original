"""Agente de revisão factual, jurídica e de qualidade. Nenhum conteúdo entra na fila sem passar aqui."""

from __future__ import annotations

import hashlib
import re
from urllib.parse import urlparse

from . import midia
from .config import EMAIL_OFICIAL, HOSTS_PERMITIDOS
from .pesquisa import LICENCAS_ACEITAS
from .redacao import AFIRMACOES_APP, AVISO_EMERGENCIA, AVISO_IDENTIFICACAO

LIMITE_LEGENDA_IG = 2200
LIMITE_HASHTAGS = 5
NOTA_MINIMA = 70
SIMILARIDADE_MAXIMA = 0.6

# Alegações médicas, de consumo ou promessas que nunca podem aparecer.
PROIBIDAS = [
    (re.compile(p, re.I), motivo) for p, motivo in (
        (r"\bcur(a|ar|am|ou|ativ[oa]s?)\b", "alegação de cura"),
        (r"\bcicatriza", "alegação terapêutica"),
        (r"\btratamento\b|\btrata(r)? (doen|infec|feridas|queimad)", "alegação de tratamento"),
        (r"\brem[eé]dio\b|\bmedicamento natural\b", "planta apresentada como remédio"),
        (r"propriedades? (medicinais|terap[eê]uticas)|efeitos? medicina", "alegação medicinal"),
        (r"benef[ií]cios? (para|à) (a )?sa[uú]de|faz bem (para|à)", "alegação de benefício à saúde"),
        (r"\bprevine\b|\bcombate\b|\bimunidade\b|anti-?inflamat|desintox|emagrec", "alegação de saúde"),
        (r"\bmilagr", "promessa milagrosa"),
        (r"\bgarantid[oa]s?\b|\bgarantimos\b|\b100 ?%", "promessa de resultado"),
        (r"\bsem riscos?\b|seguro para (consumo|comer|ingerir|uso)|pode (comer|ingerir|consumir)", "garantia de segurança"),
        (r"\bcomest[ií]vel\b|\bch[aá] de\b|\bdose\b|\binfus[aã]o\b", "orientação de consumo"),
        (r"ilimitad|gr[aá]tis para sempre|o melhor app|mais preciso|precis[aã]o de \d", "promessa comercial"),
        (r"R\$|US\$|\bpre[cç]o|\bpromo[cç][aã]o|\bdesconto|\bcupom", "preço ou promoção (regra comercial)"),
        (r"\bdiagn[oó]stico m[eé]dico", "promessa médica"),
    )
]

# Proteção tecnológica: nada de fornecedores, modelos, hospedagem ou arquitetura em texto público.
TECNOLOGIA = re.compile(
    r"\b(gemini|google cloud|vertex|openai|chat ?gpt|gpt-?\d|claude|anthropic|railway|stripe|mercado ?pago|"
    r"fastapi|sqlite|postgres|uvicorn|python|hugging ?face|comfyui|wan ?2\.2|higgsfield|llm)\b", re.I)
URL = re.compile(r"https?://[^\s)]+|www\.[^\s)]+", re.I)
EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")
BOILERPLATE = (AVISO_EMERGENCIA, AVISO_IDENTIFICACAO, *AFIRMACOES_APP)


def hash_texto(texto):
    return hashlib.sha256(" ".join(texto.lower().split()).encode()).hexdigest()


def _miolo(texto):
    linhas = []
    for linha in texto.splitlines():
        l = linha.strip()
        if not l or l.startswith("#") or l.startswith("Foto:") or l in BOILERPLATE or "PLANET-IA" in l:
            continue
        linhas.append(l)
    return " ".join(linhas).lower()


def similaridade(a, b):
    def pedacos(t):
        palavras = re.findall(r"\w+", _miolo(t))
        return {" ".join(palavras[i:i + 3]) for i in range(max(0, len(palavras) - 2))}
    x, y = pedacos(a), pedacos(b)
    if not x or not y:
        return 0.0
    return len(x & y) / len(x | y)


def revisar(conteudo, fatos, historico_legendas=(), licenca=None):
    """Devolve (aprovado, nota, motivos). `historico_legendas` = legendas recentes já aprovadas/publicadas."""
    motivos, nota = [], 100
    legendas = [conteudo.get("legenda_ig") or "", conteudo.get("legenda_fb") or ""]
    textos_arte = " ".join(" ".join(str(v) for v in s.values()) for s in (conteudo.get("brief") or {}).get("slides", []))
    tudo = "\n".join(legendas + [textos_arte])

    for padrao, motivo in PROIBIDAS:
        if padrao.search(tudo):
            motivos.append(f"proibido: {motivo}")
    if TECNOLOGIA.search(tudo):
        motivos.append("proibido: cita fornecedor ou tecnologia interna")
    for url in URL.findall(tudo):
        alvo = urlparse(url if url.startswith("http") else "https://" + url)
        if alvo.scheme != "https" or alvo.hostname not in HOSTS_PERMITIDOS:
            motivos.append(f"link não autorizado: {alvo.hostname}")
    for email in EMAIL.findall(tudo):
        if email.lower() != EMAIL_OFICIAL:
            motivos.append("e-mail diferente do oficial")

    # Fatos e fontes
    if conteudo["angulo"] == "app":
        # Divulgação só com os textos públicos aprovados do próprio app: nada de funcionalidade inventada.
        from .redacao import AFIRMACOES_APP
        if not any(a in tudo for a in AFIRMACOES_APP):
            motivos.append("divulgação sem texto aprovado do app")
    if conteudo["angulo"] != "app":
        if not fatos:
            motivos.append("sem fato com fonte")
        for f in fatos:
            if not f.url.startswith("https://") or not f.fonte:
                motivos.append(f"fato sem fonte verificável: {f.campo}")
            if f.texto not in tudo:
                motivos.append(f"fato alterado em relação à fonte: {f.campo}")
        if conteudo["formato"] != "stories" and "Fonte:" not in legendas[0]:
            motivos.append("legenda sem citação da fonte")
    if any(f.grupo == "seguranca" for f in fatos) and AVISO_EMERGENCIA not in legendas[0]:
        motivos.append("conteúdo de toxicidade sem aviso de emergência")
    if conteudo["angulo"] in {"app", "seguranca", "ficha"} and AVISO_IDENTIFICACAO not in legendas[0]:
        motivos.append("sem aviso de que a foto não garante segurança")

    # Licenças de imagem
    credito = (conteudo.get("brief") or {}).get("credito")
    if licenca is not None:
        if licenca.strip().lower() not in LICENCAS_ACEITAS:
            motivos.append(f"licença de imagem não permitida: {licenca}")
        if not credito or credito not in legendas[0] or credito not in legendas[1]:
            motivos.append("foto sem crédito de autoria e licença")

    # Limites das plataformas
    if len(legendas[0]) > LIMITE_LEGENDA_IG:
        motivos.append("legenda acima de 2.200 caracteres")
    if len(re.findall(r"(?<!\w)#\w+", legendas[0])) > LIMITE_HASHTAGS:
        motivos.append("hashtags em excesso")
    if re.search(r"(?<![\w.])@\w", legendas[0]):
        motivos.append("menção a perfil não revisada")

    # Mídia
    motivos += midia.conferir(conteudo.get("midias") or [], conteudo["formato"])

    # Repetição
    atual = hash_texto(legendas[0])
    for anterior in historico_legendas:
        if hash_texto(anterior) == atual:
            motivos.append("duplicado: legenda idêntica a uma já usada")
            break
        if similaridade(legendas[0], anterior) > SIMILARIDADE_MAXIMA:
            motivos.append("repetitivo: muito parecido com conteúdo recente")
            break

    # Nota de qualidade
    miolo = _miolo(legendas[0])
    if conteudo["formato"] in {"feed", "reels"} and conteudo["angulo"] != "app" and licenca is None:
        nota -= 30
    if len(miolo) < 60:
        nota -= 20
    if fatos and all(len(f.texto) < 40 for f in fatos):
        nota -= 15
    if conteudo["formato"] != "stories" and "#" not in legendas[0]:
        nota -= 10
    if nota < NOTA_MINIMA:
        motivos.append(f"qualidade abaixo do mínimo ({nota})")
    return not motivos, nota, motivos
