#!/usr/bin/env python3
# SUBSTITUÍDO em 24/12/2026 por ferramentas/estudio/ (molde único causava repetição). Mantido só como histórico.
"""Gera as 10 peças de 20/12/2026 (posicionamento: PLANET-IA é um APLICATIVO de IA para plantas).

Usa só telas reais do aplicativo capturadas localmente (pasta demo) e imagens já aprovadas da página de vendas.
Saída: OUT/<HHMM_formato_nome>/ com arte(s) e, para Reels, reel.mp4 + capa.jpg.
"""
import json, subprocess, sys
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont, ImageFilter

DEMO = Path.cwd()  # pasta com as capturas (rode capturar.js nela)
REPO = Path(__file__).resolve().parents[2]
OUT = Path(sys.argv[1] if len(sys.argv) > 1 else DEMO / "pecas")
FB = "/usr/share/fonts/opentype/inter/InterDisplay-Bold.otf"
FS = "/usr/share/fonts/opentype/inter/Inter-SemiBold.otf"
FR = "/usr/share/fonts/opentype/inter/Inter-Regular.otf"
VERDE_ESC, VERDE, CLARO, CREME = (10, 44, 26), (22, 101, 52), (200, 240, 110), (246, 250, 244)
ICONE = Image.open(REPO / "plantia/static/pwa/planet-ia-512.png").convert("RGBA")
TELAS = {n: Image.open(DEMO / f"{n}.png").convert("RGB") for n in
         ("01_inicio", "02_foto", "03_resultado", "04_ficha_full", "05_botanica_full")}
JIBOIA = Image.open(REPO / "pagina-vendas/site/assets/planta-jiboia.webp").convert("RGB")
TRILHA = Image.open(REPO / "pagina-vendas/site/assets/cenas/cena-trilha.webp").convert("RGB")
FICHA = TELAS["04_ficha_full"]
BOT = TELAS["05_botanica_full"]


def fonte(caminho, tam):
    return ImageFont.truetype(caminho, tam)


def quebrar(d, texto, f, largura):
    linhas = []
    for par in texto.split("\n"):
        atual = ""
        for p in par.split():
            teste = (atual + " " + p).strip()
            if d.textlength(teste, font=f) <= largura:
                atual = teste
            else:
                linhas.append(atual)
                atual = p
        linhas.append(atual)
    return linhas


def texto(im, xy, t, f, cor, largura, entre=1.18, alinhar="left"):
    d = ImageDraw.Draw(im)
    x, y = xy
    for linha in quebrar(d, t, f, largura):
        w = d.textlength(linha, font=f)
        xx = x + (largura - w) / 2 if alinhar == "center" else x
        d.text((xx, y), linha, font=f, fill=cor)
        y += int(f.size * entre)
    return y


def fundo(w, h):
    im = Image.new("RGB", (w, h), VERDE_ESC)
    g = Image.linear_gradient("L").resize((w, h))
    claro = Image.new("RGB", (w, h), (18, 78, 42))
    return Image.composite(claro, im, g)


def marca(im, x, y, tam=96, sub=True):
    caixa = Image.new("RGBA", (tam, tam), (0, 0, 0, 0))
    m = Image.new("L", (tam, tam), 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, tam - 1, tam - 1), radius=tam // 4, fill=255)
    branco = Image.new("RGBA", (tam, tam), (255, 255, 255, 255))
    branco.alpha_composite(ICONE.resize((int(tam * .86),) * 2, Image.LANCZOS), (int(tam * .07),) * 2)
    caixa.paste(branco, (0, 0), m)
    im.paste(caixa, (x, y), caixa)
    d = ImageDraw.Draw(im)
    d.text((x + tam + 24, y + (6 if sub else tam // 2 - 30)), "PLANET-IA", font=fonte(FB, 52), fill=CREME)
    if sub:
        d.text((x + tam + 26, y + 62), "Aplicativo de IA para plantas", font=fonte(FS, 30), fill=CLARO)


def celular(tela, largura, altura_tela=None, desloc=0):
    """Moldura de celular com a tela real. tela: imagem 1170 px de largura; desloc: rolagem em px da tela."""
    bw = int(largura * 0.035)
    wt = largura - 2 * bw
    esc = wt / tela.width
    ht = altura_tela or int(844 * 3 * esc)
    visivel = int(ht / esc)
    desloc = max(0, min(desloc, tela.height - visivel - 900))  # nunca mostra o fim da página (rodapé)
    recorte = tela.crop((0, int(desloc), tela.width, int(desloc) + int(ht / esc))).resize((wt, ht), Image.LANCZOS)
    corpo = Image.new("RGBA", (largura, ht + 2 * bw), (0, 0, 0, 0))
    d = ImageDraw.Draw(corpo)
    d.rounded_rectangle((0, 0, largura - 1, ht + 2 * bw - 1), radius=int(largura * .12), fill=(12, 16, 14, 255))
    m = Image.new("L", (wt, ht), 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, wt - 1, ht - 1), radius=int(largura * .09), fill=255)
    corpo.paste(recorte, (bw, bw), m)
    return corpo


def colar_sombra(im, obj, x, y):
    s = Image.new("RGBA", (obj.width + 80, obj.height + 80), (0, 0, 0, 0))
    s.paste((0, 0, 0, 120), (40, 50, 40 + obj.width, 50 + obj.height), obj.split()[3])
    s = s.filter(ImageFilter.GaussianBlur(24))
    im.paste(s, (x - 40, y - 40), s)
    im.paste(obj, (x, y), obj)


def foto_redonda(foto, w, h, r=40):
    esc = max(w / foto.width, h / foto.height)
    f = foto.resize((int(foto.width * esc) + 1, int(foto.height * esc) + 1), Image.LANCZOS)
    f = f.crop(((f.width - w) // 2, (f.height - h) // 2, (f.width - w) // 2 + w, (f.height - h) // 2 + h))
    m = Image.new("L", (w, h), 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, w - 1, h - 1), radius=r, fill=255)
    o = Image.new("RGBA", (w, h))
    o.paste(f, (0, 0), m)
    return o


def selo(im, x, y, t, f=None):
    f = f or fonte(FS, 34)
    d = ImageDraw.Draw(im)
    w = d.textlength(t, font=f)
    d.rounded_rectangle((x, y, x + w + 48, y + f.size + 30), radius=(f.size + 30) // 2, fill=CLARO)
    d.text((x + 24, y + 13), t, font=f, fill=VERDE_ESC)
    return y + f.size + 30


def y_de(tela, frac):
    return int(tela.height * frac)


# ---------- localizar trechos das telas (posições aproximadas, conferidas visualmente) ----------
def trecho(tela, texto_ancora_y):
    return texto_ancora_y


def story(nome, titulo, sub, tela, desloc=0, foto=None, selo_txt=None, rodape=None):
    im = fundo(1080, 1920)
    marca(im, 70, 150)
    y = 300
    if selo_txt:
        y = selo(im, 70, y, selo_txt) + 28
    y = texto(im, (70, y), titulo, fonte(FB, 84), CREME, 940, 1.08) + 14
    y = texto(im, (70, y), sub, fonte(FS, 40), (220, 236, 222), 940, 1.25) + 34
    alt = 1410 - y
    if foto is not None:
        fw = 380
        colar_sombra(im, foto_redonda(foto, fw, alt - 20), 70, y)
        cel = celular(tela, 520, alt - 2 * int(520 * .035), desloc)
        colar_sombra(im, cel, 490, y)
    else:
        largura = 720
        cel = celular(tela, largura, alt - 2 * int(largura * .035), desloc)
        colar_sombra(im, cel, (1080 - largura) // 2, y)
    if rodape:
        texto(im, (70, 1672), rodape, fonte(FR, 26), (190, 214, 196), 940, 1.25, "center")
    return im


def feed(titulo, sub, tela, desloc=0, foto=None, selo_txt=None, rodape=None):
    im = fundo(1080, 1350)
    marca(im, 64, 60, 84)
    y = 190
    if selo_txt:
        y = selo(im, 64, y, selo_txt, fonte(FS, 30)) + 22
    y = texto(im, (64, y), titulo, fonte(FB, 70), CREME, 952, 1.08) + 10
    y = texto(im, (64, y), sub, fonte(FS, 34), (220, 236, 222), 952, 1.25) + 26
    alt = 1350 - y - (110 if rodape else 60)
    if foto is not None:
        colar_sombra(im, foto_redonda(foto, 430, alt), 64, y)
        cel = celular(tela, 470, alt - 2 * int(470 * .035), desloc)
        colar_sombra(im, cel, 546, y)
    else:
        largura = min(560, int(alt * .52))
        cel = celular(tela, largura, alt - 2 * int(largura * .035), desloc)
        colar_sombra(im, cel, (1080 - largura) // 2, y)
    if rodape:
        texto(im, (64, 1350 - 92), rodape, fonte(FS, 30), CLARO, 952, 1.2, "center")
    return im


def salvar_story(im, pasta):
    pasta.mkdir(parents=True, exist_ok=True)
    im.save(pasta / "arte_original.jpg", quality=93)
    subprocess.run([sys.executable, str(Path(__file__).resolve().parents[1] / "cta_story.py"), str(pasta / "arte_original.jpg"), str(pasta / "story.jpg")], check=True)


# ---------- Reels: quadros gerados aqui e codificados com ffmpeg ----------
FPS = 30


def cena_titulo(titulo, sub, frames, extra=None):
    base = fundo(1080, 1920)
    marca(base, 70, 330)
    y = texto(base, (70, 560), titulo, fonte(FB, 104), CREME, 940, 1.06) + 30
    texto(base, (70, y), sub, fonte(FS, 46), CLARO, 940, 1.25)
    for i in range(frames):
        yield base


def cena_celular(legenda, tela, frames, d0=0, d1=0, passo=None):
    for i in range(frames):
        t = i / max(1, frames - 1)
        t = t * t * (3 - 2 * t)
        im = fundo(1080, 1920)
        if passo:
            selo(im, 70, 250, passo, fonte(FS, 38))
        texto(im, (70, 330), legenda, fonte(FB, 68), CREME, 940, 1.1)
        cel = celular(tela, 700, 1250, d0 + (d1 - d0) * t)
        colar_sombra(im, cel, 190, 560)
        yield im


def cena_foto(foto, legenda, frames):
    for i in range(frames):
        t = i / max(1, frames - 1)
        z = 1.0 + 0.08 * t
        w, h = int(1080 * z), int(1920 * z)
        esc = max(w / foto.width, h / foto.height)
        f = foto.resize((int(foto.width * esc) + 1, int(foto.height * esc) + 1), Image.BILINEAR)
        f = f.crop(((f.width - 1080) // 2, (f.height - 1920) // 2, (f.width - 1080) // 2 + 1080, (f.height - 1920) // 2 + 1920))
        escuro = Image.new("RGB", f.size, (0, 0, 0))
        g = Image.linear_gradient("L").resize((1080, 1920)).point(lambda v: int(v * .75))
        f = Image.composite(escuro, f, g)
        texto(f, (70, 1350), legenda, fonte(FB, 76), CREME, 940, 1.1)
        yield f


def cena_final(frames):
    base = fundo(1080, 1920)
    marca(base, 70, 380)
    y = texto(base, (70, 600), "Tire uma foto de uma planta e descubra tudo sobre ela.", fonte(FB, 92), CREME, 940, 1.08) + 40
    y = texto(base, (70, y), "PLANET-IA — Tudo o que gostaria de saber sobre as plantas na palma da mão.", fonte(FS, 44), CLARO, 940, 1.25) + 60
    d = ImageDraw.Draw(base)
    d.rounded_rectangle((70, y, 1010, y + 220), radius=44, fill=(14, 58, 30), outline=CLARO, width=5)
    d.text((120, y + 40), "Experimente grátis", font=fonte(FB, 62), fill=CREME)
    d.text((120, y + 128), "planet.meuqi.ia.br · link na bio", font=fonte(FS, 44), fill=CLARO)
    for i in range(frames):
        yield base


def reel(pasta, cenas, capa):
    pasta.mkdir(parents=True, exist_ok=True)
    capa.save(pasta / "capa.jpg", quality=92)
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "1080x1920", "-r", str(FPS),
           "-i", "-", "-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=44100", "-shortest",
           "-c:v", "libx264", "-profile:v", "high", "-pix_fmt", "yuv420p", "-preset", "medium", "-crf", "20",
           "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", str(pasta / "reel.mp4")]
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    anterior = None
    for cena in cenas:
        primeiro = True
        for q in cena:
            q = q.convert("RGB")
            if primeiro and anterior is not None:  # transição curta
                for k in range(1, 9):
                    p.stdin.write(Image.blend(anterior, q, k / 9).tobytes())
            p.stdin.write(q.tobytes())
            anterior, primeiro = q, False
    p.stdin.close()
    if p.wait():
        raise SystemExit("ffmpeg falhou")


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).parent))
    import posicoes as P  # posições de rolagem nas telas reais
    gerar = __import__("pecas_20_12")
    gerar.gerar(globals(), P, OUT)
