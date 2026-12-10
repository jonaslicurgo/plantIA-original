#!/usr/bin/env python3
"""Generate the full PWA icon set (Android, iOS, favicon, iOS splash screens) from one brand image.

Usage example:
    python make_icons.py --source logo.png --crop 383,139,738,383 --name "MY-APP" \
        --background "#ffffff" --splash-background "#173c2c" --out static/pwa --prefix my-app

--crop keeps only the brand symbol (for instance without an old wordmark). Pixels close to
--source-background become transparent, so a flat logo background does not show as a box.
Requires Pillow. Prints the files written; it never deletes anything.
"""
import argparse
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFont

# iPhone/iPad portrait splash sizes (pixels) with the CSS device size and pixel ratio for the media query.
SPLASH = [
    (750, 1334, 375, 667, 2), (828, 1792, 414, 896, 2), (1170, 2532, 390, 844, 3),
    (1179, 2556, 393, 852, 3), (1206, 2622, 402, 874, 3), (1242, 2688, 414, 896, 3),
    (1284, 2778, 428, 926, 3), (1290, 2796, 430, 932, 3), (1320, 2868, 440, 956, 3),
    (1536, 2048, 768, 1024, 2), (1640, 2360, 820, 1180, 2),
]
FONTS = ["/usr/share/fonts/opentype/inter/Inter-Bold.otf",
         "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"]


def rgb(value):
    value = value.lstrip("#")
    return tuple(int(value[i:i + 2], 16) for i in (0, 2, 4))


def symbol(source, crop, source_background, threshold):
    image = Image.open(source).convert("RGBA")
    if crop:
        image = image.crop(crop)
    if source_background:
        # Alpha from the distance to the flat background: soft edges stay soft.
        flat = Image.new("RGB", image.size, rgb(source_background))
        distance = ImageChops.difference(image.convert("RGB"), flat).convert("L")
        alpha = distance.point(lambda v: 0 if v < threshold else min(255, (v - threshold) * 6))
        image.putalpha(ImageChops.multiply(alpha, image.getchannel("A")))
    box = image.getbbox()
    return image.crop(box) if box else image


def place(mark, size, share, background):
    canvas = Image.new("RGBA", (size, size), background + (255,) if background else (0, 0, 0, 0))
    item = mark.copy()
    item.thumbnail((round(size * share), round(size * share)), Image.LANCZOS)
    canvas.alpha_composite(item, ((size - item.width) // 2, (size - item.height) // 2))
    return canvas


def font(size, path=None):
    for candidate in ([path] if path else []) + FONTS:
        if candidate and Path(candidate).is_file():
            return ImageFont.truetype(candidate, size)
    return ImageFont.load_default(size)


def splash(mark, width, height, name, background, card, text_color, font_path):
    canvas = Image.new("RGBA", (width, height), background + (255,))
    side = round(min(width, height) * 0.34)
    tile = place(mark, side, 0.74, card)
    radius = side // 5
    mask = Image.new("L", (side, side), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, side - 1, side - 1), radius, fill=255)
    top = (height - side) // 2 - side // 6
    canvas.paste(tile, ((width - side) // 2, top), mask)
    if name:
        draw = ImageDraw.Draw(canvas)
        face = font(round(side * 0.2), font_path)
        box = draw.textbbox((0, 0), name, font=face)
        draw.text(((width - (box[2] - box[0])) // 2 - box[0], top + side + side // 5), name, font=face, fill=text_color)
    return canvas.convert("RGB")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--source", required=True)
    parser.add_argument("--crop", help="x0,y0,x1,y1 of the symbol inside the source")
    parser.add_argument("--source-background", default=None, help="flat background colour to make transparent, e.g. #f7f8f9")
    parser.add_argument("--threshold", type=int, default=18)
    parser.add_argument("--name", default="", help="app name written on the splash screens")
    parser.add_argument("--background", default="#ffffff", help="icon background (icons must be opaque for iOS)")
    parser.add_argument("--splash-background", default="#ffffff")
    parser.add_argument("--splash-text", default="#ffffff")
    parser.add_argument("--font", default=None)
    parser.add_argument("--out", required=True)
    parser.add_argument("--prefix", default="app")
    parser.add_argument("--no-splash", action="store_true")
    args = parser.parse_args()

    crop = tuple(int(v) for v in args.crop.split(",")) if args.crop else None
    mark = symbol(args.source, crop, args.source_background, args.threshold)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    bg = rgb(args.background)
    files = {
        # "any": the platform shows it as is; leave a small margin.
        f"{args.prefix}-192.png": place(mark, 192, 0.80, bg),
        f"{args.prefix}-512.png": place(mark, 512, 0.80, bg),
        # "maskable": Android may cut up to a circle of 80% diameter; keep the mark inside ~60%.
        f"{args.prefix}-maskable-512.png": place(mark, 512, 0.58, bg),
        # iOS rounds the corners itself and shows black where the icon is transparent.
        f"{args.prefix}-apple-180.png": place(mark, 180, 0.76, bg),
        f"{args.prefix}-favicon-48.png": place(mark, 48, 0.92, bg),
    }
    if not args.no_splash:
        for width, height, *_ in SPLASH:
            files[f"{args.prefix}-splash-{width}x{height}.png"] = splash(
                mark, width, height, args.name, rgb(args.splash_background), bg, rgb(args.splash_text), args.font)
    for name, image in files.items():
        (image.convert("RGB") if name.endswith(".png") and "splash" not in name else image).save(out / name, optimize=True)
        print(out / name)
    print("\nSplash <link> tags:")
    for width, height, css_w, css_h, ratio in SPLASH:
        if not args.no_splash:
            print(f'<link rel="apple-touch-startup-image" href="/{args.out.rstrip("/")}/{args.prefix}-splash-{width}x{height}.png" '
                  f'media="(device-width: {css_w}px) and (device-height: {css_h}px) and (-webkit-device-pixel-ratio: {ratio}) and (orientation: portrait)">')


if __name__ == "__main__":
    main()
