"""Agentes de brief visual e de produção de mídia.

Provedores autorizados:
- `cartoes_locais`: artes geradas localmente (Pillow + ffmpeg), sem custo, a partir das fotos licenciadas do
  banco botânico e da identidade visual do app;
- `biblioteca_aprovada`: peças já aprovadas em `campanha/` (vídeo de 18 s e imagens), usadas sem alteração.
- `banco_fotos` (banco_imagens.py): fotografias com licença comercial gratuita pela API oficial do Unsplash,
  com download registrado e manifesto de licença por foto (LICENCAS-FOTOS.json). Sem custo.
- Provedores pagos ou externos (geração de imagem/vídeo por IA) ficam DESLIGADOS: exigem autorização e orçamento.
"""

from __future__ import annotations

import shutil
import subprocess
import textwrap
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

from .pesquisa import RAIZ

VERDE = (23, 60, 44)        # #173c2c (cor do tema do app)
VERDE_ESCURO = (15, 22, 19)  # #0f1613
DESTAQUE = (61, 220, 132)    # #3ddc84
TEXTO = (234, 242, 236)      # #eaf2ec
TAMANHOS = {"feed": (1080, 1350), "carrossel": (1080, 1350), "stories": (1080, 1920), "reels": (1080, 1920)}
LOGO = RAIZ / "plantia/static/pwa/planet-ia-192.png"
APROVADOS = {
    "video_institucional": RAIZ / "campanha/videos/planet-ia-18s-9x16-pt-BR.mp4",
    "imagem_institucional": RAIZ / "campanha/imagens/post-1x1.jpg",
    "story_institucional": RAIZ / "campanha/imagens/capa-9x16.jpg",
}
LIMITE_IMAGEM = 8 * 1024 * 1024  # limite de imagem do Instagram


def _fonte(tamanho, negrito=False):
    candidatos = (
        "/usr/share/fonts/opentype/inter/Inter-Bold.otf" if negrito else "/usr/share/fonts/opentype/inter/Inter-Regular.otf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if negrito else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    )
    for caminho in candidatos:
        if Path(caminho).is_file():
            return ImageFont.truetype(caminho, tamanho)
    return ImageFont.load_default(size=tamanho)


def brief(conteudo, especie, fatos):
    """Brief visual: o que a arte mostra, em que formato, com quais créditos e texto alternativo."""
    formato, angulo = conteudo["formato"], conteudo["angulo"]
    largura, altura = TAMANHOS[formato]
    if angulo == "app" and formato == "carrossel":
        from .redacao import PASSOS_APP
        slides = [{"rotulo": "COMO FUNCIONA", "titulo": "Descubra o universo das plantas com uma única foto.",
                   "subtitulo": "PLANET-IA", "foto": False}]
        slides += [{"rotulo": f"PASSO {i}", "titulo": p, "foto": False} for i, p in enumerate(PASSOS_APP, 1)]
        slides.append({"titulo": "Conheça o PLANET-IA", "texto": "Link na bio.",
                       "aviso": "Foto não garante segurança para consumo ou uso medicinal."})
        return {"formato": formato, "dimensoes": [largura, altura], "provedor": "cartoes_locais",
                "paleta": ["#173c2c", "#0f1613", "#3ddc84", "#eaf2ec"], "tipografia": "Inter (fallback DejaVu Sans)",
                "campos": [], "fatos_texto": [], "slides": slides,
                "texto_alternativo": "Carrossel em cards: como o PLANET-IA identifica plantas por foto, em três passos."}
    if angulo == "app":
        base = "video_institucional" if formato == "reels" else (
            "story_institucional" if formato == "stories" else "imagem_institucional")
        return {"formato": formato, "dimensoes": [largura, altura], "provedor": "biblioteca_aprovada",
                "peca_aprovada": base, "campos": [], "texto_alternativo": "Peça institucional aprovada do PLANET-IA.",
                "slides": []}
    nome = especie.nome_popular
    slides = []
    rotulo = ROTULOS.get(angulo)
    if formato == "carrossel":
        capa = [f for f in fatos if f.campo in {"family", "common_name"}]
        corpo = [f for f in fatos if f not in capa]
        slides.append({"rotulo": rotulo, "titulo": nome, "subtitulo": especie.nome_cientifico,
                       **({"texto": f"{_titulo_fato(capa[0].campo)}: {capa[0].texto}", "fonte": capa[0].fonte} if capa else {}),
                       "foto": especie.tem_foto})
        slides += [{"titulo": _titulo_fato(f.campo), "texto": f.texto, "fonte": f.fonte} for f in corpo]
        slides.append({"titulo": "Conheça o PLANET-IA", "texto": "Fichas botânicas com fontes citadas. Link na bio.",
                       "aviso": "Foto não garante segurança para consumo ou uso medicinal."})
    else:
        f = fatos[0]
        slides.append({"rotulo": rotulo, "titulo": nome, "subtitulo": especie.nome_cientifico, "texto": f.texto,
                       "fonte": f.fonte, "foto": especie.tem_foto})
    return {
        "formato": formato, "dimensoes": [largura, altura], "provedor": "cartoes_locais",
        "paleta": ["#173c2c", "#0f1613", "#3ddc84", "#eaf2ec"], "tipografia": "Inter (fallback DejaVu Sans)",
        "campos": [f.campo for f in fatos], "fatos_texto": [f.texto for f in fatos], "slides": slides,
        "texto_alternativo": f"Foto de {nome} ({especie.nome_cientifico}) com texto informativo." if especie.tem_foto
        else f"Cartão informativo sobre {nome} ({especie.nome_cientifico}).",
        "credito": especie.foto.credito() if especie.tem_foto else None,
        "duracao_s": 8 if formato == "reels" else None,
    }


def _titulo_fato(campo):
    return {"family": "Família", "common_name": "Nome popular", "origin": "Origem", "traits": "Características",
            "light": "Luz", "watering": "Rega", "indoors_outdoors": "Onde cultivar", "pests": "Pragas comuns",
            "toxic": "Atenção", "human_toxicity": "Pessoas", "animal_toxicity": "Animais de estimação",
            "toxic_parts": "Partes de atenção", "exposure": "Contato", "pollinators": "Polinizadores",
            "invasive": "Espécie invasora"}.get(campo, "Você sabia?")


def _fundo(tamanho, foto):
    if foto:
        img = ImageOps.fit(Image.open(foto).convert("RGB"), tamanho, Image.LANCZOS, centering=(0.5, 0.4))
        sombra = Image.new("RGB", tamanho, VERDE_ESCURO)
        return Image.blend(img, sombra, 0.35)
    img = Image.new("RGB", tamanho, VERDE)
    d = ImageDraw.Draw(img)
    for y in range(tamanho[1]):  # degradê vertical discreto
        t = y / tamanho[1]
        d.line([(0, y), (tamanho[0], y)], fill=tuple(int(VERDE[i] * (1 - t) + VERDE_ESCURO[i] * t) for i in range(3)))
    return img


ROTULOS = {"curiosidade": "VOCÊ SABIA?", "cuidado": "CUIDADOS", "seguranca": "ATENÇÃO", "ficha": "FICHA BOTÂNICA",
           "app": "PLANET-IA"}


def _linhas(slide, grande):
    """Blocos de texto (texto, fonte, cor, largura em caracteres, espaço antes)."""
    k = 1.25 if grande else 1.0
    blocos = []
    if slide.get("rotulo"):
        blocos.append((slide["rotulo"], _fonte(int(30 * k), True), (167, 180, 172), 40, 0))
    blocos.append((slide.get("titulo", ""), _fonte(int(64 * k), True), DESTAQUE, int(24 / k), 8))
    if slide.get("subtitulo"):
        blocos.append((slide["subtitulo"], _fonte(int(36 * k)), TEXTO, int(42 / k), 6))
    if slide.get("texto"):
        blocos.append((slide["texto"], _fonte(int(44 * k)), TEXTO, int(38 / k), 28))
    if slide.get("fonte"):
        blocos.append((f"Fonte: {slide['fonte']}", _fonte(30), (167, 180, 172), 56, 22))
    if slide.get("aviso"):
        blocos.append((slide["aviso"], _fonte(30), (167, 180, 172), 56, 22))
    return [(textwrap.wrap(t, w) or [""], f, c, antes) for t, f, c, w, antes in blocos]


def _altura(blocos):
    return sum(antes + len(linhas) * int(f.size * 1.25) for linhas, f, _c, antes in blocos)


def _cartao(slide, tamanho, foto, credito):
    img = _fundo(tamanho, foto)
    w, h = tamanho
    d = ImageDraw.Draw(img, "RGBA")
    blocos = _linhas(slide, grande=not foto)
    altura = _altura(blocos) + 96
    rodape = 150
    topo = (h - rodape - altura - 48) if foto else max(80, (h - rodape - altura) // 2)
    d.rounded_rectangle([48, topo, w - 48, topo + altura], radius=36, fill=(15, 22, 19, 225))
    y = topo + 48
    for linhas, fonte, cor, antes in blocos:
        y += antes
        for linha in linhas:
            d.text((96, y), linha, font=fonte, fill=cor)
            y += int(fonte.size * 1.25)
    if LOGO.is_file():
        logo = Image.open(LOGO).convert("RGBA").resize((96, 96))
        img.paste(logo, (48, h - 128), logo)
    d.text((160, h - 104), "PLANET-IA", font=_fonte(40, True), fill=TEXTO)
    if credito:
        yc = h - 116
        for linha in textwrap.wrap(credito, 52):
            d.text((480, yc), linha, font=_fonte(22), fill=(200, 210, 204))
            yc += 27
    return img


def produzir(conteudo, especie, destino, rapido=False):
    """Gera os arquivos de mídia do conteúdo em `destino` e devolve a lista de caminhos."""
    destino = Path(destino)
    destino.mkdir(parents=True, exist_ok=True)
    b = conteudo["brief"]
    if b["provedor"] == "biblioteca_aprovada":
        origem = APROVADOS[b["peca_aprovada"]]
        if not origem.is_file():
            raise FileNotFoundError(f"peça aprovada ausente: {origem.name}")
        copia = destino / f"{conteudo['id']}{origem.suffix}"
        shutil.copyfile(origem, copia)  # cópia byte a byte: a peça aprovada não é alterada
        return [str(copia)]
    tamanho = tuple(b["dimensoes"])
    foto = especie.foto.arquivo if especie and especie.tem_foto else None
    arquivos = []
    for i, slide in enumerate(b["slides"], 1):
        usa_foto = foto if slide.get("foto") else None
        img = _cartao(slide, tamanho, usa_foto, b.get("credito") if usa_foto else None)
        caminho = destino / f"{conteudo['id']}-{i:02d}.jpg"
        img.save(caminho, "JPEG", quality=90, optimize=True)
        arquivos.append(str(caminho))
    if conteudo["formato"] == "reels":
        arquivos = [str(_video_de_cartao(Path(arquivos[0]), destino / f"{conteudo['id']}.mp4", rapido))]
    return arquivos


def _video_de_cartao(imagem, saida, rapido=False):
    """Movimento de câmera lento (Ken Burns) sobre o cartão: H.264 + AAC silencioso, 9:16, 30 fps."""
    if not shutil.which("ffmpeg"):
        raise RuntimeError("ffmpeg indisponível")
    duracao, escala = (2, "270:480") if rapido else (8, "1080:1920")
    quadros = duracao * 30
    filtro = (f"scale=2160:-1,zoompan=z='min(zoom+0.0008,1.08)':d={quadros}:"
              f"x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s={escala.replace(':', 'x')}:fps=30,format=yuv420p")
    comando = ["ffmpeg", "-y", "-loglevel", "error", "-loop", "1", "-i", str(imagem),
               "-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=48000",
               "-vf", filtro, "-t", str(duracao), "-c:v", "libx264", "-preset", "veryfast", "-crf", "21",
               "-c:a", "aac", "-b:a", "128k", "-shortest", "-movflags", "+faststart", str(saida)]
    subprocess.run(comando, check=True, timeout=600)
    return saida


def conferir(arquivos, formato):
    """Controle técnico mínimo antes da revisão: existência, dimensões e tamanho."""
    problemas = []
    for caminho in arquivos:
        p = Path(caminho)
        if not p.is_file():
            problemas.append(f"arquivo ausente: {p.name}")
            continue
        if p.suffix.lower() in {".jpg", ".jpeg", ".png"}:
            if p.stat().st_size > LIMITE_IMAGEM:
                problemas.append(f"imagem acima de 8 MB: {p.name}")
            with Image.open(p) as img:
                if img.width < 600 or img.width > 1440:
                    problemas.append(f"largura fora do aceito pelo Instagram: {p.name}")
                proporcao = img.width / img.height
                if formato in {"stories", "reels"} and not 0.5 <= proporcao <= 0.6:
                    problemas.append(f"Stories/Reels devem ser 9:16: {p.name}")
                if formato in {"feed", "carrossel"} and not 0.79 <= proporcao <= 1.92:
                    problemas.append(f"proporção fora de 4:5 a 1,91:1: {p.name}")
    if formato == "carrossel" and not 2 <= len(arquivos) <= 10:
        problemas.append("carrossel precisa de 2 a 10 itens")
    return problemas
