"""Genera icon-192.png, icon-512.png e icon-512-maskable.png para PWA AgriCerdos.
Ejecutar desde la carpeta del proyecto: python static/icons/generate_icons.py"""
from __future__ import annotations

import os
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

# Colores alineados con base.html (tema oscuro + acentos)
BG = (15, 23, 42, 255)  # #0f172a
STAMP = (34, 197, 94, 255)  # #22c55e
ACCENT = (245, 158, 11, 255)  # #f59e0b


def _font(size_px: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    windir = os.environ.get("WINDIR", r"C:\Windows")
    for name in ("arialbd.ttf", "segoeuib.ttf", "calibrib.ttf"):
        p = Path(windir) / "Fonts" / name
        if p.is_file():
            try:
                return ImageFont.truetype(str(p), size_px)
            except OSError:
                pass
    return ImageFont.load_default()


def draw_icon(out_size: int, maskable: bool) -> Image.Image:
    """Icono: sello redondeado verde, aro ámbar, letra A."""
    img = Image.new("RGBA", (out_size, out_size), BG)
    draw = ImageDraw.Draw(img)

    # Zona segura maskable: contenido más chico y centrado
    pad = int(out_size * (0.14 if maskable else 0.06))
    w = out_size - 2 * pad
    x0, y0 = pad, pad
    x1, y1 = pad + w, pad + w
    r = max(8, w // 5)

    draw.rounded_rectangle([x0, y0, x1, y1], radius=r, fill=STAMP)

    # Aro ámbar interior
    m2 = int(w * 0.12)
    ix0, iy0 = x0 + m2, y0 + m2
    ix1, iy1 = x1 - m2, y1 - m2
    ir = max(6, (ix1 - ix0) // 6)
    draw.rounded_rectangle([ix0, iy0, ix1, iy1], radius=ir, outline=ACCENT, width=max(2, out_size // 64))

    # Letra A (AgriCerdos)
    fsize = int(w * 0.52)
    font = _font(fsize)
    text = "A"
    if hasattr(draw, "textbbox"):
        bbox = draw.textbbox((0, 0), text, font=font)
        tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    else:
        tw, th = draw.textsize(text, font=font)
    tx = (out_size - tw) // 2
    ty = (out_size - th) // 2 - int(out_size * 0.04)
    draw.text((tx, ty), text, fill=ACCENT, font=font)

    return img


def main() -> None:
    root = Path(__file__).resolve().parent
    specs = [
        ("icon-192.png", 192, False),
        ("icon-512.png", 512, False),
        ("icon-512-maskable.png", 512, True),
    ]
    for name, size, mask in specs:
        im = draw_icon(size, mask)
        path = root / name
        im.save(path, "PNG", optimize=True)
        print("OK", path)


if __name__ == "__main__":
    main()
