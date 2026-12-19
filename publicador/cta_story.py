#!/usr/bin/env python3
"""Aplica a chamada para a página de vendas (link da bio) na área segura de um Story 1080x1920.

Uso: python3 publicador/cta_story.py ENTRADA.jpg SAIDA.jpg
A faixa fica entre y=1440 e y=1650: acima dos 250 px de baixo (campo de resposta do Instagram)
e longe dos 250 px de cima (perfil e barra de progresso). Não altera o resto da arte.
"""
import sys
from PIL import Image, ImageDraw, ImageFont

B = "/usr/share/fonts/opentype/inter/Inter-Bold.otf"
S = "/usr/share/fonts/opentype/inter/Inter-SemiBold.otf"
VERDE, CLARO = (14, 58, 30, 235), (200, 240, 110, 255)
TOPO, BASE, X0, X1 = 1440, 1650, 70, 1010


def aplicar(entrada, saida):
    im = Image.open(entrada).convert("RGB")
    if im.size != (1080, 1920):
        raise SystemExit(f"Story precisa ter 1080x1920 (recebido {im.size})")
    camada = Image.new("RGBA", im.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(camada)
    d.rounded_rectangle((X0, TOPO, X1, BASE), radius=44, fill=VERDE, outline=CLARO, width=5)
    # seta para cima (aponta para o perfil / link da bio)
    cx, cy = X0 + 95, (TOPO + BASE) // 2
    d.polygon([(cx, cy - 46), (cx - 38, cy + 4), (cx - 14, cy + 4), (cx - 14, cy + 46), (cx + 14, cy + 46),
               (cx + 14, cy + 4), (cx + 38, cy + 4)], fill=CLARO)
    f1, f2 = ImageFont.truetype(B, 50), ImageFont.truetype(S, 46)
    tx = X0 + 175
    d.text((tx, TOPO + 42), "Acesse o link da bio", font=f1, fill=(255, 255, 255, 255))
    d.text((tx, TOPO + 112), "planet.meuqi.ia.br", font=f2, fill=CLARO)
    assert d.textlength("Acesse o link da bio", font=f1) + tx < X1 - 30
    Image.alpha_composite(im.convert("RGBA"), camada).convert("RGB").save(saida, quality=93)


if __name__ == "__main__":
    aplicar(sys.argv[1], sys.argv[2])
