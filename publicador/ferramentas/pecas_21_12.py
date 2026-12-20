"""Conteúdo das 10 peças de 21/12/2026 — posicionamento de aplicativo (regra permanente de marketing).

Tema da semana: plantas de presente no Natal. Telas reais do app (captura local) + cenas aprovadas da página de vendas
(ilustrativas: a legenda informa "cena ilustrativa").
Autorização permanente do proprietário (20/12/2026) para orgânicos que passem nas verificações obrigatórias.
"""
import json

DATA = "2026-12-21"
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
    G["salvar_story"](G["story"]("", "Ganhou uma planta de presente?",
        "Tire uma foto com o aplicativo PLANET-IA e descubra a espécie e como cuidar dela.",
        B, P.BOT_TOPO, foto=G["JIBOIA"], selo_txt="APLICATIVO DE IA"), OUT / "0800_story_ganhou-uma-planta")
    reg("0800_story_ganhou-uma-planta", "story", "08:00", "Ganhou uma planta de presente?")

    # 02 — 09:00 Reel: planta nova em casa
    capa = G["story"]("", "Planta nova em casa?", "Uma foto no PLANET-IA e você já sabe como cuidar.", T["02_foto"],
                      foto=C["cuidado"], selo_txt="APLICATIVO DE IA")
    G["reel"](OUT / "0900_reel_planta-nova-em-casa", [
        G["cena_foto"](C["cuidado"], "Chegou uma planta nova em casa?", 80),
        G["cena_celular"]("Abra o PLANET-IA", T["01_inicio"], 70, passo="PASSO 1"),
        G["cena_celular"]("Tire uma foto da planta", T["02_foto"], 70, passo="PASSO 2"),
        G["cena_celular"]("O aplicativo analisa a imagem", T["02_analisando"], 60, passo="PASSO 3"),
        G["cena_celular"]("Veja rega, luz e temperatura ideais", F, 110, P.FICHA_CUIDADOS, P.FICHA_CUIDADOS + 1600),
        G["cena_final"](90)], capa)
    ig, fb = legendas("🎁🌿 Chegou uma planta nova em casa e você não sabe por onde começar?\n\n"
                      "Abra o aplicativo PLANET-IA, tire uma foto e veja a espécie identificada, quanto regar, "
                      "quanta luz ela gosta e os problemas mais comuns.",
                      "Tire uma foto de uma planta e descubra tudo sobre ela com o PLANET-IA. Experimente grátis!",
                      "#PlantaDePresente #Natal #Plantas", ILUSTRATIVA)
    reg("0900_reel_planta-nova-em-casa", "reel", "09:00", "Planta nova em casa?", legenda=ig, legenda_facebook=fb)

    # 03 — 10:30 Story: luz
    G["salvar_story"](G["story"]("", "Sol, meia-sombra ou luz indireta?",
        "Fotografe sua planta no PLANET-IA: a ficha mostra a luz e a rega recomendadas para a espécie.",
        F, P.FICHA_CUIDADOS, selo_txt="CUIDADOS NO APP"), OUT / "1030_story_luz-ideal")
    reg("1030_story_luz-ideal", "story", "10:30", "Sol, meia-sombra ou luz indireta?")

    # 04 — 12:00 Feed: presente de Natal
    arte = G["feed"]("Vai dar uma planta de presente neste Natal?",
        "Indique o PLANET-IA junto: uma foto no aplicativo mostra a espécie, os cuidados e os alertas de toxicidade.",
        T["03_resultado"], foto=C["familia"], selo_txt="APLICATIVO DE IA", rodape="Experimente grátis · link na bio")
    (OUT / "1200_feed_presente-de-natal").mkdir(parents=True, exist_ok=True)
    arte.save(OUT / "1200_feed_presente-de-natal/arte.jpg", quality=93)
    ig, fb = legendas("🎄 Planta é um presente lindo, mas quem ganha sempre pergunta: \"e agora, como cuido?\"\n\n"
                      "Com o aplicativo PLANET-IA, basta tirar uma foto: a inteligência artificial analisa a imagem e "
                      "mostra a espécie, os cuidados, as características e os alertas de toxicidade para pessoas e pets.\n\n"
                      "📱 Presenteie a planta e indique o app.",
                      "Experimente gratuitamente o PLANET-IA: 3 consultas grátis por mês, sem cartão de crédito.",
                      "#Natal #PresenteDeNatal #Plantas", ILUSTRATIVA)
    reg("1200_feed_presente-de-natal", "feed", "12:00", "Vai dar uma planta de presente neste Natal?",
        legenda=ig, legenda_facebook=fb)

    # 05 — 13:30 Story: gato curioso
    G["salvar_story"](G["story"]("", "Gato curioso em casa?",
        "Antes de decorar com plantas, fotografe cada uma no PLANET-IA e consulte a toxicidade, com fontes citadas.",
        B, P.BOT_TOXICIDADE, selo_txt="FICHA BOTÂNICA",
        rodape="Informação orientativa. Em caso de suspeita de intoxicação, procure um veterinário."),
        OUT / "1330_story_gato-curioso")
    reg("1330_story_gato-curioso", "story", "13:30", "Gato curioso em casa?")

    # 06 — 15:00 Reel: a ficha completa
    capa = G["story"]("", "O que a ficha do PLANET-IA mostra", "Uma foto e a ficha completa da sua planta.",
                      F, P.FICHA_TABELA, selo_txt="APLICATIVO DE IA")
    G["reel"](OUT / "1500_reel_ficha-completa", [
        G["cena_titulo"]("Uma foto. A ficha completa da planta.", "Veja o que aparece no aplicativo PLANET-IA.", 60),
        G["cena_celular"]("Nome popular, espécie e confiança", F, 80, P.FICHA_TOPO, P.FICHA_TOPO + 600),
        G["cena_celular"]("Família, tipo e dificuldade", F, 90, P.FICHA_TABELA, P.FICHA_TABELA + 1200),
        G["cena_celular"]("Rega, luz, temperatura e substrato", F, 100, P.FICHA_CUIDADOS, P.FICHA_CUIDADOS + 1800),
        G["cena_celular"]("Pragas e problemas comuns", F, 90, P.FICHA_PROBLEMAS - 900, P.FICHA_PROBLEMAS),
        G["cena_final"](90)], capa)
    ig, fb = legendas("🔎 O que aparece quando você fotografa uma planta no PLANET-IA?\n\n"
                      "✅ nome popular e espécie\n✅ família, tipo e nível de dificuldade\n"
                      "✅ rega, luz, temperatura e substrato\n✅ pragas e problemas comuns\n\n"
                      "Tudo no aplicativo, na palma da sua mão. As informações são orientativas.",
                      "Fotografe sua planta e experimente grátis.", "#CuidadosComPlantas #Plantas")
    reg("1500_reel_ficha-completa", "reel", "15:00", "O que a ficha do PLANET-IA mostra", legenda=ig, legenda_facebook=fb)

    # 07 — 16:30 Story: grátis
    G["salvar_story"](G["story"]("", "3 consultas grátis por mês",
        "Sem cartão de crédito. Tire uma foto no aplicativo PLANET-IA e descubra a sua planta.",
        T["03_resultado"], selo_txt="GRÁTIS"), OUT / "1630_story_consultas-gratis")
    reg("1630_story_consultas-gratis", "story", "16:30", "3 consultas grátis por mês")

    # 08 — 18:00 Feed: pragas e problemas
    arte = G["feed"]("Folha manchada, seca ou com bichinhos?",
        "Fotografe a planta no aplicativo PLANET-IA e veja as pragas e os problemas mais comuns da espécie.",
        F, P.FICHA_PROBLEMAS - 600, selo_txt="RECURSO DO APP", rodape="Experimente grátis · link na bio")
    (OUT / "1800_feed_pragas-e-problemas").mkdir(parents=True, exist_ok=True)
    arte.save(OUT / "1800_feed_pragas-e-problemas/arte.jpg", quality=93)
    ig, fb = legendas("🍂 Folhas amarelas, pontas secas, cochonilhas…\n\nNo PLANET-IA, você tira uma foto, o aplicativo "
                      "identifica a planta e a ficha mostra as pragas e os problemas mais comuns da espécie, com dicas "
                      "de cuidado. As informações são orientativas e não substituem um profissional.",
                      "Tire uma foto da sua planta e experimente grátis.", "#PragasDePlantas #JardimEmCasa")
    reg("1800_feed_pragas-e-problemas", "feed", "18:00", "Folha manchada, seca ou com bichinhos?",
        legenda=ig, legenda_facebook=fb)

    # 09 — 19:30 Reel: curiosidade
    capa = G["story"]("", "Que planta é essa?", "Fotografe com o PLANET-IA e descubra.", T["02_foto"],
                      foto=C["retrato"], selo_txt="APLICATIVO DE IA")
    G["reel"](OUT / "1930_reel_que-planta-e-essa", [
        G["cena_foto"](C["retrato"], "Viu uma planta e bateu a curiosidade?", 90),
        G["cena_celular"]("Tire uma foto com o PLANET-IA", T["02_foto"], 75),
        G["cena_celular"]("Descubra a espécie identificada", T["03_resultado"], 80),
        G["cena_celular"]("Consulte a toxicidade, com fontes", B, 100, P.BOT_TOXICIDADE, P.BOT_TOXICIDADE + 1800),
        G["cena_final"](90)], capa)
    ig, fb = legendas("🤔🌿 Viu uma planta bonita e ficou se perguntando qual é?\n\nAbra o aplicativo PLANET-IA, tire uma "
                      "foto e descubra a espécie, os cuidados e os alertas de toxicidade, com as fontes citadas.",
                      "Tire uma foto de uma planta e descubra tudo sobre ela. Grátis para começar.",
                      "#QuePlantaEEssa #Natureza #Plantas", ILUSTRATIVA)
    reg("1930_reel_que-planta-e-essa", "reel", "19:30", "Que planta é essa?", legenda=ig, legenda_facebook=fb)

    # 10 — 21:00 Story: slogan
    G["salvar_story"](G["story"]("", "Tudo o que gostaria de saber sobre as plantas na palma da mão.",
        "Tire uma foto e descubra com o aplicativo PLANET-IA.", B, P.BOT_IDENTIDADE, selo_txt="PLANET-IA"),
        OUT / "2100_story_slogan")
    reg("2100_story_slogan", "story", "21:00", "Tudo o que gostaria de saber sobre as plantas na palma da mão")
    print(len(pecas), "peças em", OUT)
