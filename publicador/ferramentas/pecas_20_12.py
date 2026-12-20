"""Conteúdo das 10 peças de 20/12/2026 — posicionamento de aplicativo (regra permanente de marketing)."""
import json

DATA = "2026-12-20"
LINK = "https://planet.meuqi.ia.br"
TAGS = "#PlanetIA #AplicativoDePlantas #IdentificadorDePlantas #InteligenciaArtificial"


def legendas(corpo, chamada, tags):
    ig = f"{corpo}\n\n{chamada}\n👉 Acesse pelo link na bio.\n\n{TAGS} {tags}".strip()
    fb = f"{corpo}\n\n{chamada}\n👉 Experimente grátis: {LINK}\n\n{TAGS} {tags}".strip()
    return ig, fb


def gerar(G, P, OUT):
    F, B, T = G["FICHA"], G["BOT"], G["TELAS"]
    pecas = []

    def reg(pasta, formato, hora, titulo, **extra):
        p = {"data": DATA, "hora": hora, "formato": formato, "titulo": titulo, "redes": ["instagram", "facebook"],
             "aprovada": False, "regra_marketing": True}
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

    # 01 — 08:00 Story
    G["salvar_story"](G["story"]("", "Você conhece essa planta?",
        "Tire uma foto com o aplicativo PLANET-IA e descubra a espécie, os cuidados e muito mais.",
        B, P.BOT_TOPO, foto=G["JIBOIA"], selo_txt="APLICATIVO DE IA"), OUT / "0800_story_conhece-essa-planta")
    reg("0800_story_conhece-essa-planta", "story", "08:00", "Você conhece essa planta?")

    # 02 — 09:00 Reel: como funciona
    capa = G["story"]("", "Como funciona o PLANET-IA", "Uma foto. A planta identificada. Todas as informações.", T["01_inicio"],
                      selo_txt="APLICATIVO DE IA")
    G["reel"](OUT / "0900_reel_como-funciona", [
        G["cena_titulo"]("Como funciona o aplicativo PLANET-IA", "Uma foto. Todas as respostas sobre a sua planta.", 60),
        G["cena_celular"]("Abra o app e toque em Tirar foto", T["01_inicio"], 75, passo="PASSO 1"),
        G["cena_celular"]("Fotografe a planta", T["02_foto"], 75, passo="PASSO 2"),
        G["cena_celular"]("Receba a identificação da espécie", B, 120, P.BOT_TOPO, P.BOT_TOXICIDADE + 600, passo="PASSO 3"),
        G["cena_celular"]("E os cuidados explicados", F, 90, P.FICHA_CUIDADOS, P.FICHA_CUIDADOS + 1400),
        G["cena_final"](90)], capa)
    ig, fb = legendas("📸 Como funciona o PLANET-IA?\n\n1️⃣ Abra o aplicativo\n2️⃣ Tire uma foto da planta\n"
                      "3️⃣ Veja a espécie identificada, os cuidados, as características e os alertas de toxicidade.\n\n"
                      "Tire uma foto de uma planta e descubra tudo sobre ela com o PLANET-IA.",
                      "Experimente grátis!", "#Plantas #ComoFunciona")
    reg("0900_reel_como-funciona", "reel", "09:00", "Como funciona o PLANET-IA", legenda=ig, legenda_facebook=fb)

    # 03 — 10:30 Story: folhas amarelas
    G["salvar_story"](G["story"]("", "Folhas amarelas na jiboia?",
        "A ficha da planta no PLANET-IA mostra rega, luz, temperatura e problemas comuns. Fotografe a sua e confira.",
        F, P.FICHA_CUIDADOS, selo_txt="CUIDADOS NO APP"), OUT / "1030_story_folhas-amarelas")
    reg("1030_story_folhas-amarelas", "story", "10:30", "Folhas amarelas na jiboia?")

    # 04 — 12:00 Feed: texto do proprietário
    arte = G["feed"]("Você conhece essa planta?",
        "Aponte a câmera, tire uma foto e o aplicativo PLANET-IA mostra a espécie, os cuidados e muito mais.",
        B, P.BOT_TOPO, foto=G["JIBOIA"], selo_txt="APLICATIVO DE IA", rodape="Experimente grátis · link na bio")
    (OUT / "1200_feed_conhece-essa-planta").mkdir(parents=True, exist_ok=True)
    arte.save(OUT / "1200_feed_conhece-essa-planta/arte.jpg", quality=93)
    corpo = ("🌿 VOCÊ CONHECE ESSA PLANTA?\n\nImagine apontar a câmera do seu celular para uma planta e descobrir "
             "informações sobre ela em segundos!\n\nCom o aplicativo PLANET-IA, a inteligência artificial analisa a "
             "fotografia e apresenta informações sobre a espécie, características, cuidados, possíveis doenças, "
             "toxicidade e muito mais.\n\n📱 Um verdadeiro assistente botânico na palma da sua mão.")
    ig = (f"{corpo}\n\nExperimente gratuitamente o PLANET-IA!\n👉 Acesse pelo link na bio.\n\n"
          "#PlanetIA #AplicativoDePlantas #InteligenciaArtificial #IdentificadorDePlantas #Jardinagem #Natureza")
    fb = (f"{corpo}\n\nExperimente gratuitamente o PLANET-IA!\n👉 {LINK}\n\n"
          "#PlanetIA #AplicativoDePlantas #InteligenciaArtificial #IdentificadorDePlantas #Jardinagem #Natureza")
    reg("1200_feed_conhece-essa-planta", "feed", "12:00", "Você conhece essa planta?", legenda=ig, legenda_facebook=fb)

    # 05 — 13:30 Story: pets e toxicidade
    G["salvar_story"](G["story"]("", "Tem pet em casa?",
        "O PLANET-IA reúne informações de toxicidade para cães e gatos, com as fontes citadas. Fotografe a planta e consulte.",
        B, P.BOT_TOXICIDADE, selo_txt="FICHA BOTÂNICA",
        rodape="Informação orientativa. Em caso de suspeita de intoxicação, procure um veterinário."),
        OUT / "1330_story_tem-pet")
    reg("1330_story_tem-pet", "story", "13:30", "Tem pet em casa?")

    # 06 — 15:00 Reel: tudo o que o app mostra
    capa = G["story"]("", "Tudo o que o PLANET-IA mostra com uma foto", "Espécie, cuidados, toxicidade, usos e ambiente.",
                      B, P.BOT_TOXICIDADE, selo_txt="APLICATIVO DE IA")
    G["reel"](OUT / "1500_reel_tudo-que-o-app-mostra", [
        G["cena_titulo"]("Uma foto. Tudo isto sobre a sua planta.", "Veja o que o aplicativo PLANET-IA mostra.", 60),
        G["cena_celular"]("Nome, espécie e família", B, 75, P.BOT_TOPO, P.BOT_TOPO + 300),
        G["cena_celular"]("Toxicidade, com fontes citadas", B, 120, P.BOT_TOXICIDADE, P.BOT_TOXICIDADE + 2200),
        G["cena_celular"]("Identidade, habitat e usos", B, 105, P.BOT_IDENTIDADE, P.BOT_USOS),
        G["cena_celular"]("Cuidados, pragas e problemas comuns", F, 105, P.FICHA_CUIDADOS, P.FICHA_PROBLEMAS - 600),
        G["cena_final"](90)], capa)
    ig, fb = legendas("🌿 Uma foto, e o PLANET-IA mostra:\n\n✅ espécie e família\n✅ cuidados de rega, luz e substrato\n"
                      "✅ pragas e problemas comuns\n✅ toxicidade para pessoas e animais, com fontes citadas\n"
                      "✅ usos e ambiente ideal\n\nTudo no aplicativo, na palma da sua mão. As informações são orientativas.",
                      "Fotografe sua planta e experimente grátis.", "#Plantas #CuidadosComPlantas")
    reg("1500_reel_tudo-que-o-app-mostra", "reel", "15:00", "Tudo o que o PLANET-IA mostra", legenda=ig, legenda_facebook=fb)

    # 07 — 16:30 Story: grátis
    G["salvar_story"](G["story"]("", "Experimente o PLANET-IA grátis",
        "3 consultas gratuitas por mês, sem cartão de crédito. Tire uma foto e descubra a sua planta.",
        T["01_inicio"], selo_txt="GRÁTIS"), OUT / "1630_story_experimente-gratis")
    reg("1630_story_experimente-gratis", "story", "16:30", "Experimente o PLANET-IA grátis")

    # 08 — 18:00 Feed: caderno
    arte = G["feed"]("Seu caderno de plantas no celular",
        "Depois da análise, registre rega, adubação, poda e floração no Caderno da planta do aplicativo PLANET-IA.",
        T["03_resultado"], selo_txt="RECURSO DO APP", rodape="Experimente grátis · link na bio")
    (OUT / "1800_feed_caderno-da-planta").mkdir(parents=True, exist_ok=True)
    arte.save(OUT / "1800_feed_caderno-da-planta/arte.jpg", quality=93)
    ig, fb = legendas("📓 Você lembra quando regou sua planta pela última vez?\n\nNo PLANET-IA, você tira uma foto, "
                      "o aplicativo identifica a planta e abre o Caderno da planta: anote regas, adubações, podas, "
                      "transplantes e florações com um toque.",
                      "Comece seu caderno grátis.", "#JardimEmCasa #Plantas")
    reg("1800_feed_caderno-da-planta", "feed", "18:00", "Seu caderno de plantas no celular", legenda=ig, legenda_facebook=fb)

    # 09 — 19:30 Reel: do passeio ao resultado
    capa = G["story"]("", "Viu uma planta no passeio?", "Fotografe com o PLANET-IA e descubra qual é.", T["02_foto"],
                      foto=G["TRILHA"], selo_txt="APLICATIVO DE IA")
    G["reel"](OUT / "1930_reel_do-passeio-ao-resultado", [
        G["cena_foto"](G["TRILHA"], "Viu uma planta no passeio e ficou curioso?", 90),
        G["cena_celular"]("Fotografe com o PLANET-IA", T["02_foto"], 75),
        G["cena_celular"]("Descubra o nome, a espécie e a família", B, 90, P.BOT_TOPO, P.BOT_TOPO + 500),
        G["cena_celular"]("Saiba onde e como cultivar", B, 90, P.BOT_USOS, P.BOT_AMBIENTE),
        G["cena_final"](90)], capa)
    ig, fb = legendas("🚶‍♀️🌿 Viu uma planta bonita no passeio e ficou com vontade de saber qual é?\n\n"
                      "Abra o PLANET-IA, tire uma foto e o aplicativo mostra a espécie, a família, os cuidados e "
                      "onde ela cresce melhor.",
                      "Tire uma foto de uma planta e descubra tudo sobre ela. Grátis para começar.",
                      "#Natureza #Trilha #Plantas")
    reg("1930_reel_do-passeio-ao-resultado", "reel", "19:30", "Viu uma planta no passeio?", legenda=ig, legenda_facebook=fb)

    # 10 — 21:00 Story: slogan
    G["salvar_story"](G["story"]("", "Tudo o que gostaria de saber sobre as plantas na palma da mão.",
        "Tire uma foto e descubra com o aplicativo PLANET-IA.", F, P.FICHA_TABELA, selo_txt="PLANET-IA"),
        OUT / "2100_story_slogan")
    reg("2100_story_slogan", "story", "21:00", "Tudo o que gostaria de saber sobre as plantas na palma da mão")
    print(len(pecas), "peças em", OUT)
