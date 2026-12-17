"""Agente de copy (português do Brasil). Só usa fatos com fonte e afirmações institucionais aprovadas."""

from __future__ import annotations

import hashlib
from urllib.parse import urlencode

from .config import URL_PAGINA_VENDAS

AVISO_IDENTIFICACAO = ("Uma identificação por foto não garante segurança para consumo, contato ou uso medicinal. "
                       "Na dúvida, consulte um profissional.")
AVISO_EMERGENCIA = ("Suspeita de intoxicação? Procure um centro de informação toxicológica ou um serviço de "
                    "emergência; para animais, um veterinário.")

# Afirmações sobre o produto que podem ser usadas (correspondem a funções existentes no app).
# Textos públicos aprovados do próprio app (plantia/locales/pt-BR.json, chaves landing.*), usados literalmente:
# a divulgação não promete nada além do que o app já diz.
PASSOS_APP = ("Tire uma foto.", "A inteligência artificial analisa.", "Descubra informações sobre sua planta.")
AFIRMACOES_APP = (
    "Descubra o nome da sua planta a partir de uma foto.",
    "Veja sinais de possíveis problemas e orientações de cuidado.",
    "Organize suas plantas e acompanhe os cuidados.",
    "Explore espécies, nomes e referências botânicas.",
)

GANCHOS = {
    "curiosidade": ("Você conhece a {nome}?", "Um detalhe sobre a {nome} que pouca gente repara:",
                    "Botânica em um minuto: {nome} ({cientifico})."),
    "cuidado": ("Como a {nome} gosta de viver:", "Cultivando {nome}? Comece por aqui.",
                "Luz e ambiente certos para a {nome}:"),
    "seguranca": ("Tem pets ou crianças em casa? Conheça os cuidados com a {nome}.",
                  "{nome}: bonita, comum e merece atenção.", "Antes de levar uma {nome} para casa, saiba isto:"),
    "ficha": ("Ficha botânica: {nome} ({cientifico}).", "Conheça a {nome} em poucos cards.",
              "Tudo o que as fontes dizem sobre a {nome}, em resumo:"),
    "app": ("Viu uma planta e ficou na dúvida sobre o nome?", "Sua curiosidade botânica cabe no bolso.",
            "Conhecer as plantas ao redor começa com uma foto."),
}

HASHTAGS = {
    "base": ("#plantas", "#botanica"),
    "flower": ("#flores",), "herb": ("#ervas",), "succulent": ("#suculentas",), "cactus": ("#cactos",),
    "foliage": ("#plantasdeinterior",), "tree": ("#arvores",), "fruit": ("#frutiferas",),
    "seguranca": ("#petsemcasa",), "cuidado": ("#jardinagem",), "app": ("#planetia",),
}


# Campos de valor curto ganham rótulo na legenda ("Família: Araceae").
ROTULOS_CURTOS = {"family": "Família", "common_name": "Nome popular", "pests": "Pragas comuns",
                  "growth_form": "Forma de crescimento", "biome": "Bioma"}


def _escolha(opcoes, semente):
    indice = int(hashlib.sha256(semente.encode()).hexdigest(), 16) % len(opcoes)
    return opcoes[indice]


def link_rastreado(rede, conteudo_id):
    meio = {"instagram": "social", "facebook": "social"}[rede]
    consulta = urlencode({"utm_source": rede, "utm_medium": meio, "utm_campaign": "organico-planet-ia",
                          "utm_content": conteudo_id})
    return f"{URL_PAGINA_VENDAS}/?{consulta}"


def hashtags(angulo, categorias):
    tags = list(HASHTAGS["base"])
    for chave in (angulo, *categorias):
        for tag in HASHTAGS.get(chave, ()):
            if tag not in tags:
                tags.append(tag)
    return tags[:5]


def _cta(rede, conteudo_id, formato):
    if formato == "stories":
        # A API não permite figurinha de link em Stories: o convite aponta para o perfil.
        return "Conheça o app PLANET-IA: acesse o link do perfil."
    if rede == "instagram":
        return "Identifique plantas por foto no app PLANET-IA. O link está na bio."
    return f"Conheça o app PLANET-IA e crie sua conta grátis: {link_rastreado(rede, conteudo_id)}"


def escrever(conteudo, especie, fatos, foto_credito=None):
    """Retorna (legenda_instagram, legenda_facebook, hashtags). Textos curtos, factuais e com fontes."""
    angulo, formato, cid = conteudo["angulo"], conteudo["formato"], conteudo["id"]
    nome = especie.nome_popular if especie else "PLANET-IA"
    cientifico = especie.nome_cientifico if especie else ""
    gancho = _escolha(GANCHOS[angulo], cid).format(nome=nome, cientifico=cientifico)
    corpo = []
    if angulo == "app" and formato == "carrossel":
        corpo.append("Como funciona: " + " ".join(f"{i}. {p}" for i, p in enumerate(PASSOS_APP, 1)))
        corpo.append(_escolha(AFIRMACOES_APP, cid + "a"))
    elif angulo == "app":
        corpo.append(_escolha(AFIRMACOES_APP, cid + "a"))
    for fato in fatos:
        rotulo = ROTULOS_CURTOS.get(fato.campo)
        texto = f"{rotulo}: {fato.texto}" if rotulo else fato.texto
        corpo.append(f"• {texto} (Fonte: {fato.fonte})")
    avisos = []
    if angulo == "seguranca" or any(f.grupo == "seguranca" for f in fatos):
        avisos.append(AVISO_EMERGENCIA)
    if angulo in {"app", "seguranca", "ficha"}:
        avisos.append(AVISO_IDENTIFICACAO)
    tags = hashtags(angulo, especie.categorias if especie else ())
    legendas = []
    for rede in ("instagram", "facebook"):
        partes = [gancho, "\n".join(corpo), *avisos, _cta(rede, cid, formato)]
        if foto_credito:
            partes.append(foto_credito)
        if formato != "stories":
            partes.append(" ".join(tags))
        legendas.append("\n\n".join(p for p in partes if p).strip())
    return legendas[0], legendas[1], tags
