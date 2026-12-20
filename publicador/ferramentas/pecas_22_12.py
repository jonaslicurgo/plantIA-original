"""Conteúdo das 10 peças de 21/12/2026 — posicionamento de aplicativo (regra permanente de marketing).

Tema do dia: verão e cuidados do dia a dia. Telas reais do app (captura local) + cenas aprovadas da página de vendas
(ilustrativas: a legenda informa "cena ilustrativa").
Autorização permanente do proprietário (20/12/2026) para orgânicos que passem nas verificações obrigatórias.
"""
import json

DATA = "2026-12-22"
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
    G["salvar_story"](G["story"]("", "Calor forte por aí?",
        "Fotografe sua planta no PLANET-IA e confira na ficha a rega e a luz recomendadas para a espécie.",
        B, P.BOT_TOPO, foto=G["JIBOIA"], selo_txt="APLICATIVO DE IA"), OUT / "0800_story_calor-forte")
    reg("0800_story_calor-forte", "story", "08:00", "Calor forte por aí?")

    # 02 — 09:00 Reel: planta nova em casa
    capa = G["story"]("", "Cada planta tem seu jeito", "Uma foto no PLANET-IA mostra os cuidados da espécie.", T["02_foto"],
                      foto=C["apresentadora"], selo_txt="APLICATIVO DE IA")
    G["reel"](OUT / "0900_reel_cada-planta-tem-seu-jeito", [
        G["cena_foto"](C["apresentadora"], "Cada planta tem um jeito certo de cuidar", 80),
        G["cena_celular"]("Abra o PLANET-IA", T["01_inicio"], 70, passo="PASSO 1"),
        G["cena_celular"]("Tire uma foto da planta", T["02_foto"], 70, passo="PASSO 2"),
        G["cena_celular"]("O aplicativo analisa a imagem", T["02_analisando"], 60, passo="PASSO 3"),
        G["cena_celular"]("Veja rega, luz e temperatura ideais", F, 110, P.FICHA_CUIDADOS, P.FICHA_CUIDADOS + 1600),
        G["cena_final"](90)], capa)
    ig, fb = legendas("🌿 Cada planta tem um jeito certo de cuidar: rega, luz, temperatura, substrato.\n\n"
                      "Abra o aplicativo PLANET-IA, tire uma foto e veja a espécie identificada, quanto regar, "
                      "quanta luz ela gosta e os problemas mais comuns.",
                      "Tire uma foto de uma planta e descubra tudo sobre ela com o PLANET-IA. Experimente grátis!",
                      "#CuidadosComPlantas #Verao #Plantas", ILUSTRATIVA)
    reg("0900_reel_cada-planta-tem-seu-jeito", "reel", "09:00", "Cada planta tem seu jeito", legenda=ig, legenda_facebook=fb)

    # 03 — 10:30 Story: luz
    G["salvar_story"](G["story"]("", "Regar todo dia no verão?",
        "Depende da espécie. Fotografe no PLANET-IA e veja a orientação de rega da sua planta.",
        F, P.FICHA_CUIDADOS, selo_txt="CUIDADOS NO APP"), OUT / "1030_story_regar-todo-dia")
    reg("1030_story_regar-todo-dia", "story", "10:30", "Regar todo dia no verão?")

    # 04 — 12:00 Feed: jardim no celular
    arte = G["feed"]("Seu jardim inteiro no celular",
        "Fotografe cada planta com o PLANET-IA e guarde fichas, cuidados e anotações no aplicativo.",
        T["03_resultado"], foto=C["dupla"], selo_txt="APLICATIVO DE IA", rodape="Experimente grátis · link na bio")
    (OUT / "1200_feed_jardim-no-celular").mkdir(parents=True, exist_ok=True)
    arte.save(OUT / "1200_feed_jardim-no-celular/arte.jpg", quality=93)
    ig, fb = legendas("🪴 Quantas plantas você tem em casa? E lembra o nome de todas?\n\n"
                      "Com o aplicativo PLANET-IA, basta tirar uma foto: a inteligência artificial analisa a imagem e "
                      "mostra a espécie, os cuidados, as características e os alertas de toxicidade para pessoas e pets.\n\n"
                      "📱 Fotografe uma por uma e monte o seu jardim no app.",
                      "Experimente gratuitamente o PLANET-IA: 3 consultas grátis por mês, sem cartão de crédito.",
                      "#JardimEmCasa #Plantas #MinhasPlantas", ILUSTRATIVA)
    reg("1200_feed_jardim-no-celular", "feed", "12:00", "Seu jardim inteiro no celular",
        legenda=ig, legenda_facebook=fb)

    # 05 — 13:30 Story: gato curioso
    G["salvar_story"](G["story"]("", "Cachorro que mastiga tudo?",
        "Fotografe as plantas da casa no PLANET-IA e consulte os alertas de toxicidade para cães e gatos, com fontes citadas.",
        B, P.BOT_TOXICIDADE, selo_txt="FICHA BOTÂNICA",
        rodape="Informação orientativa. Em caso de suspeita de intoxicação, procure um veterinário."),
        OUT / "1330_story_cachorro-curioso")
    reg("1330_story_cachorro-curioso", "story", "13:30", "Cachorro que mastiga tudo?")

    # 06 — 15:00 Reel: a ficha completa
    capa = G["story"]("", "Do vaso ao resultado em segundos", "Veja o PLANET-IA funcionando.",
                      F, P.FICHA_TABELA, selo_txt="APLICATIVO DE IA")
    G["reel"](OUT / "1500_reel_do-vaso-ao-resultado", [
        G["cena_titulo"]("Do vaso ao resultado em segundos", "O aplicativo PLANET-IA funcionando.", 60),
        G["cena_celular"]("Toque em Tirar foto", T["01_inicio"], 70),
        G["cena_celular"]("Fotografe a planta", T["02_foto"], 70),
        G["cena_celular"]("O app analisa a imagem", T["02_analisando"], 60),
        G["cena_celular"]("E mostra a espécie identificada", T["03_resultado"], 90),
        G["cena_celular"]("Com a ficha botânica e as fontes", B, 100, P.BOT_TOPO, P.BOT_TOPO + 1400),
        G["cena_final"](90)], capa)
    ig, fb = legendas("⏱️ Do vaso ao resultado: abra o aplicativo PLANET-IA, tire uma foto e veja a espécie identificada, "
                      "a ficha botânica com fontes citadas e os cuidados recomendados.\n\n"
                      "Tudo no aplicativo, na palma da sua mão. As informações são orientativas.",
                      "Fotografe sua planta e experimente grátis.", "#CuidadosComPlantas #Plantas")
    reg("1500_reel_do-vaso-ao-resultado", "reel", "15:00", "Do vaso ao resultado em segundos", legenda=ig, legenda_facebook=fb)

    # 07 — 16:30 Story: grátis
    G["salvar_story"](G["story"]("", "Comece grátis hoje",
        "3 consultas gratuitas por mês, sem cartão de crédito. Abra o PLANET-IA e fotografe.",
        T["01_inicio"], selo_txt="GRÁTIS"), OUT / "1630_story_comece-gratis")
    reg("1630_story_comece-gratis", "story", "16:30", "Comece grátis hoje")

    # 08 — 18:00 Feed: pragas e problemas
    arte = G["feed"]("Cochonilha, ácaro ou pulgão?",
        "Fotografe a planta no aplicativo PLANET-IA e veja as pragas e os problemas mais comuns da espécie.",
        F, P.FICHA_PROBLEMAS - 600, selo_txt="RECURSO DO APP", rodape="Experimente grátis · link na bio")
    (OUT / "1800_feed_pragas-comuns").mkdir(parents=True, exist_ok=True)
    arte.save(OUT / "1800_feed_pragas-comuns/arte.jpg", quality=93)
    ig, fb = legendas("🐛 Bichinhos brancos no caule? Teia fininha embaixo das folhas?\n\nNo PLANET-IA, você tira uma foto, o aplicativo "
                      "identifica a planta e a ficha mostra as pragas e os problemas mais comuns da espécie, com dicas "
                      "de cuidado. As informações são orientativas e não substituem um profissional.",
                      "Tire uma foto da sua planta e experimente grátis.", "#PragasDePlantas #JardimEmCasa")
    reg("1800_feed_pragas-comuns", "feed", "18:00", "Cochonilha, ácaro ou pulgão?",
        legenda=ig, legenda_facebook=fb)

    # 09 — 19:30 Reel: curiosidade
    capa = G["story"]("", "Planta bonita no caminho?", "Fotografe com o PLANET-IA e descubra.", T["02_foto"],
                      foto=C["dupla"], selo_txt="APLICATIVO DE IA")
    G["reel"](OUT / "1930_reel_planta-no-caminho", [
        G["cena_foto"](C["dupla"], "Viu uma planta bonita e quis saber o nome?", 90),
        G["cena_celular"]("Tire uma foto com o PLANET-IA", T["02_foto"], 75),
        G["cena_celular"]("Descubra a espécie identificada", T["03_resultado"], 80),
        G["cena_celular"]("Consulte a toxicidade, com fontes", B, 100, P.BOT_TOXICIDADE, P.BOT_TOXICIDADE + 1800),
        G["cena_final"](90)], capa)
    ig, fb = legendas("🚶🌺 Aquela planta bonita no caminho de casa: você sabe o nome dela?\n\nAbra o aplicativo PLANET-IA, tire uma "
                      "foto e descubra a espécie, os cuidados e os alertas de toxicidade, com as fontes citadas.",
                      "Tire uma foto de uma planta e descubra tudo sobre ela. Grátis para começar.",
                      "#Natureza #IdentificarPlantas #Plantas", ILUSTRATIVA)
    reg("1930_reel_planta-no-caminho", "reel", "19:30", "Planta bonita no caminho?", legenda=ig, legenda_facebook=fb)

    # 10 — 21:00 Story: slogan
    G["salvar_story"](G["story"]("", "Tudo o que gostaria de saber sobre as plantas na palma da mão.",
        "Tire uma foto e descubra com o aplicativo PLANET-IA.", F, P.FICHA_TOPO, selo_txt="PLANET-IA"),
        OUT / "2100_story_slogan")
    reg("2100_story_slogan", "story", "21:00", "Tudo o que gostaria de saber sobre as plantas na palma da mão")
    print(len(pecas), "peças em", OUT)
