"""Conteúdo das 10 peças de 21/12/2026 — posicionamento de aplicativo (regra permanente de marketing).

Tema do dia: véspera de Natal, presente de última hora e decoração com plantas. Telas reais do app (captura local) + cenas aprovadas da página de vendas
(ilustrativas: a legenda informa "cena ilustrativa").
Autorização permanente do proprietário (20/12/2026) para orgânicos que passem nas verificações obrigatórias.
"""
import json

DATA = "2026-12-23"
LINK = "https://planet.meuqi.ia.br"
TAGS = "#PlanetIA #AplicativoDePlantas #IdentificadorDePlantas #InteligenciaArtificial"
APROVACAO = "autorização permanente 20/12/2026 (orgânico dentro da estratégia; verificações obrigatórias aprovadas)"
ILUSTRATIVA = "Cena ilustrativa."


def legendas(corpo, chamada, tags, nota=""):
    nota = f"\n\n{nota}" if nota else ""
    ig = f"{corpo}\n\n{chamada}\n👉 Acesse pelo link na bio.{nota}\n\n{TAGS} {tags}".strip()
    fb = f"{corpo}\n\n{chamada}\n👉 Experimente grátis: {LINK}{nota}\n\n{TAGS} {tags}".strip()
    return ig, fb


def gerar(G, P, OUT):
    F, B, T, C = G["FICHA"], G["BOT"], G["TELAS"], G["CENAS"]
    pecas = []

    def reg(pasta, formato, hora, titulo, **extra):
        p = {"data": DATA, "hora": hora, "formato": formato, "titulo": titulo, "redes": ["instagram", "facebook"],
             "aprovada": True, "aprovacao": APROVACAO, "regra_marketing": True}
        if formato == "story":
            p.update({"imagem": "story.jpg", "cta_na_arte": True, "link_destino": f"{LINK} (link da bio)"})
        elif formato == "reel":
            p.update({"imagem": "capa.jpg", "video": "reel.mp4"})
        else:
            p.update({"imagem": "arte.jpg"})
        p.update(extra)
        (OUT / pasta).mkdir(parents=True, exist_ok=True)
        (OUT / pasta / "peca.json").write_text(json.dumps(p, ensure_ascii=False, indent=1))
        pecas.append((pasta, p))

    # 01 — 08:00 Story: ganhou uma planta?
    G["salvar_story"](G["story"]("", "Presente de última hora?",
        "Uma planta e o PLANET-IA: quem ganha fotografa e descobre a espécie e os cuidados.",
        B, P.BOT_TOPO, foto=G["JIBOIA"], selo_txt="APLICATIVO DE IA"), OUT / "0800_story_presente-ultima-hora")
    reg("0800_story_presente-ultima-hora", "story", "08:00", "Presente de última hora?")

    # 02 — 09:00 Reel: planta nova em casa
    capa = G["story"]("", "Decorando com plantas?", "Uma foto no PLANET-IA antes de escolher o cantinho.", T["02_foto"],
                      foto=C["familia"], selo_txt="APLICATIVO DE IA")
    G["reel"](OUT / "0900_reel_decorando-com-plantas", [
        G["cena_foto"](C["familia"], "Vai decorar a casa com plantas neste Natal?", 80),
        G["cena_celular"]("Abra o PLANET-IA", T["01_inicio"], 70, passo="PASSO 1"),
        G["cena_celular"]("Tire uma foto da planta", T["02_foto"], 70, passo="PASSO 2"),
        G["cena_celular"]("O aplicativo analisa a imagem", T["02_analisando"], 60, passo="PASSO 3"),
        G["cena_celular"]("Veja rega, luz e temperatura ideais", F, 110, P.FICHA_CUIDADOS, P.FICHA_CUIDADOS + 1600),
        G["cena_final"](90)], capa)
    ig, fb = legendas("🎄🌿 Vai decorar a casa com plantas neste Natal?\n\n"
                      "Antes de escolher o cantinho, abra o aplicativo PLANET-IA, tire uma foto e veja a luz, a rega "
                      "e os alertas de toxicidade da espécie, principalmente se há pets ou crianças em casa.",
                      "Tire uma foto de uma planta e descubra tudo sobre ela com o PLANET-IA. Experimente grátis!",
                      "#DecoracaoDeNatal #Natal #Plantas", ILUSTRATIVA)
    reg("0900_reel_decorando-com-plantas", "reel", "09:00", "Decorando com plantas?", legenda=ig, legenda_facebook=fb)

    # 03 — 10:30 Story: luz
    G["salvar_story"](G["story"]("", "Planta perto da janela ou longe dela?",
        "Fotografe sua planta no PLANET-IA: a ficha mostra a luz e a rega recomendadas para a espécie.",
        F, P.FICHA_CUIDADOS, selo_txt="CUIDADOS NO APP"), OUT / "1030_story_janela")
    reg("1030_story_janela", "story", "10:30", "Planta perto da janela ou longe dela?")

    # 04 — 12:00 Feed: ainda dá tempo
    arte = G["feed"]("Ainda dá tempo de presentear",
        "Uma planta + o PLANET-IA: uma foto no aplicativo mostra a espécie, os cuidados e os alertas de toxicidade.",
        T["03_resultado"], foto=C["familia"], selo_txt="APLICATIVO DE IA", rodape="Experimente grátis · link na bio")
    (OUT / "1200_feed_ainda-da-tempo").mkdir(parents=True, exist_ok=True)
    arte.save(OUT / "1200_feed_ainda-da-tempo/arte.jpg", quality=93)
    ig, fb = legendas("🎁 Ainda dá tempo! Planta é presente que dura o ano todo, e o PLANET-IA ajuda quem ganha a cuidar dela.\n\n"
                      "Com o aplicativo PLANET-IA, basta tirar uma foto: a inteligência artificial analisa a imagem e "
                      "mostra a espécie, os cuidados, as características e os alertas de toxicidade para pessoas e pets.\n\n"
                      "📱 Presente + aplicativo: combinação perfeita.",
                      "Experimente gratuitamente o PLANET-IA: 3 consultas grátis por mês, sem cartão de crédito.",
                      "#Natal #PresenteDeNatal #Plantas", ILUSTRATIVA)
    reg("1200_feed_ainda-da-tempo", "feed", "12:00", "Ainda dá tempo de presentear",
        legenda=ig, legenda_facebook=fb)

    # 05 — 13:30 Story: gato curioso
    G["salvar_story"](G["story"]("", "Pets e decoração de Natal",
        "Antes de pôr plantas na decoração, fotografe no PLANET-IA e consulte a toxicidade para cães e gatos, com fontes.",
        B, P.BOT_TOXICIDADE, selo_txt="FICHA BOTÂNICA",
        rodape="Informação orientativa. Em caso de suspeita de intoxicação, procure um veterinário."),
        OUT / "1330_story_pets-e-decoracao")
    reg("1330_story_pets-e-decoracao", "story", "13:30", "Pets e decoração de Natal")

    # 06 — 15:00 Reel: a ficha completa
    capa = G["story"]("", "A ficha da sua planta em uma foto", "Família, cuidados, pragas e mais.",
                      F, P.FICHA_TABELA, selo_txt="APLICATIVO DE IA")
    G["reel"](OUT / "1500_reel_ficha-da-planta", [
        G["cena_titulo"]("Uma foto. A ficha completa da planta.", "Veja o que aparece no aplicativo PLANET-IA.", 60),
        G["cena_celular"]("Nome popular, espécie e confiança", F, 80, P.FICHA_TOPO, P.FICHA_TOPO + 600),
        G["cena_celular"]("Família, tipo e dificuldade", F, 90, P.FICHA_TABELA, P.FICHA_TABELA + 1200),
        G["cena_celular"]("Rega, luz, temperatura e substrato", F, 100, P.FICHA_CUIDADOS, P.FICHA_CUIDADOS + 1800),
        G["cena_celular"]("Pragas e problemas comuns", F, 90, P.FICHA_PROBLEMAS - 900, P.FICHA_PROBLEMAS),
        G["cena_final"](90)], capa)
    ig, fb = legendas("📋 Uma foto e o PLANET-IA monta a ficha da sua planta:\n\n"
                      "✅ nome popular e espécie\n✅ família, tipo e nível de dificuldade\n"
                      "✅ rega, luz, temperatura e substrato\n✅ pragas e problemas comuns\n\n"
                      "Tudo no aplicativo, na palma da sua mão. As informações são orientativas.",
                      "Fotografe sua planta e experimente grátis.", "#CuidadosComPlantas #Plantas")
    reg("1500_reel_ficha-da-planta", "reel", "15:00", "A ficha da sua planta em uma foto", legenda=ig, legenda_facebook=fb)

    # 07 — 16:30 Story: grátis
    G["salvar_story"](G["story"]("", "Presente pra você também",
        "3 consultas gratuitas por mês no PLANET-IA, sem cartão de crédito. Experimente hoje.",
        T["03_resultado"], selo_txt="GRÁTIS"), OUT / "1630_story_presente-pra-voce")
    reg("1630_story_presente-pra-voce", "story", "16:30", "Presente pra você também")

    # 08 — 18:00 Feed: pragas e problemas
    arte = G["feed"]("Folhas caindo depois da mudança de lugar?",
        "Fotografe no aplicativo PLANET-IA e veja os problemas comuns e os cuidados recomendados para a espécie.",
        F, P.FICHA_PROBLEMAS - 600, selo_txt="RECURSO DO APP", rodape="Experimente grátis · link na bio")
    (OUT / "1800_feed_mudanca-de-lugar").mkdir(parents=True, exist_ok=True)
    arte.save(OUT / "1800_feed_mudanca-de-lugar/arte.jpg", quality=93)
    ig, fb = legendas("🍂 Mudou a planta de lugar para a decoração e ela começou a reclamar?\n\nNo PLANET-IA, você tira uma foto, o aplicativo "
                      "identifica a planta e a ficha mostra a luz, a rega e os problemas mais comuns da espécie, com dicas "
                      "de cuidado. As informações são orientativas e não substituem um profissional.",
                      "Tire uma foto da sua planta e experimente grátis.", "#CuidadosComPlantas #JardimEmCasa")
    reg("1800_feed_mudanca-de-lugar", "feed", "18:00", "Folhas caindo depois da mudança de lugar?",
        legenda=ig, legenda_facebook=fb)

    # 09 — 19:30 Reel: curiosidade
    capa = G["story"]("", "Planta da casa da família?", "Fotografe com o PLANET-IA e descubra.", T["02_foto"],
                      foto=C["retrato"], selo_txt="APLICATIVO DE IA")
    G["reel"](OUT / "1930_reel_planta-da-familia", [
        G["cena_foto"](C["retrato"], "Na casa da família tem uma planta que ninguém sabe o nome?", 90),
        G["cena_celular"]("Tire uma foto com o PLANET-IA", T["02_foto"], 75),
        G["cena_celular"]("Descubra a espécie identificada", T["03_resultado"], 80),
        G["cena_celular"]("Consulte a toxicidade, com fontes", B, 100, P.BOT_TOXICIDADE, P.BOT_TOXICIDADE + 1800),
        G["cena_final"](90)], capa)
    ig, fb = legendas("👵🌿 Na casa da família tem aquela planta que ninguém sabe o nome?\n\nAbra o aplicativo PLANET-IA, tire uma "
                      "foto e descubra a espécie, os cuidados e os alertas de toxicidade, com as fontes citadas.",
                      "Tire uma foto de uma planta e descubra tudo sobre ela. Grátis para começar.",
                      "#Natal #Familia #Plantas", ILUSTRATIVA)
    reg("1930_reel_planta-da-familia", "reel", "19:30", "Planta da casa da família?", legenda=ig, legenda_facebook=fb)

    # 10 — 21:00 Story: slogan
    G["salvar_story"](G["story"]("", "Tudo o que gostaria de saber sobre as plantas na palma da mão.",
        "Tire uma foto e descubra com o aplicativo PLANET-IA.", B, P.BOT_USOS, selo_txt="PLANET-IA"),
        OUT / "2100_story_slogan")
    reg("2100_story_slogan", "story", "21:00", "Tudo o que gostaria de saber sobre as plantas na palma da mão")
    print(len(pecas), "peças em", OUT)
