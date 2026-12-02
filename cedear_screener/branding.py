"""Identidad visual de Warrencito: pixel art de un inversor veterano tomando mate.

El dibujo se genera por código sobre una grilla de 32x32 y se exporta como SVG
(para la cabecera) o PNG (para el ícono de la pestaña del navegador).
"""

from __future__ import annotations

import io

SIZE = 32

PALETTE = {
    "H": "#f4f4f4",  # pelo canoso
    "h": "#c9c9c9",  # sombra del pelo
    "S": "#f2c48d",  # piel
    "s": "#d99a62",  # sombra de piel
    "G": "#1c1c1c",  # marco de anteojos
    "L": "#d9ecff",  # cristal
    "E": "#2a2a2a",  # ojos
    "M": "#a5463a",  # boca
    "B": "#2c3e5c",  # traje
    "b": "#1f2d45",  # sombra del traje
    "W": "#ffffff",  # camisa
    "R": "#c0392b",  # corbata
    "r": "#8e2a20",  # sombra de corbata
    "C": "#8a5a32",  # calabaza del mate
    "c": "#6b4224",  # sombra de la calabaza
    "Y": "#6f9e2c",  # yerba
    "P": "#c8ccd2",  # bombilla
    "O": "#2b2118",  # contorno
}


def _canvas() -> list[list[str]]:
    return [["." for _ in range(SIZE)] for _ in range(SIZE)]


def _ellipse(g, cx, cy, rx, ry, color, only_empty=False):
    for y in range(SIZE):
        for x in range(SIZE):
            if ((x - cx) / rx) ** 2 + ((y - cy) / ry) ** 2 <= 1.0:
                if not only_empty or g[y][x] == ".":
                    g[y][x] = color


def _rect(g, x0, y0, x1, y1, color):
    for y in range(max(0, y0), min(SIZE, y1 + 1)):
        for x in range(max(0, x0), min(SIZE, x1 + 1)):
            g[y][x] = color


def _px(g, pts, color):
    for x, y in pts:
        if 0 <= x < SIZE and 0 <= y < SIZE:
            g[y][x] = color


def _outline(g):
    """Contorno oscuro alrededor de la figura, típico del pixel art."""
    out = [row[:] for row in g]
    for y in range(SIZE):
        for x in range(SIZE):
            if g[y][x] != ".":
                continue
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                nx, ny = x + dx, y + dy
                if 0 <= nx < SIZE and 0 <= ny < SIZE and g[ny][nx] not in (".", "P"):
                    out[y][x] = "O"
                    break
    return out


def build_grid() -> list[list[str]]:
    g = _canvas()
    # Traje (hombros y torso)
    for y in range(21, SIZE):
        half = min(11, 6 + (y - 21))
        _rect(g, 14 - half, y, 14 + half, y, "B")
    _rect(g, 3, 27, 5, 31, "b")
    _rect(g, 23, 27, 25, 31, "b")
    # Camisa en V y corbata
    for i, y in enumerate(range(20, 28)):
        w = max(0, 3 - i // 2)
        _rect(g, 14 - w, y, 14 + w, y, "W")
    _rect(g, 14, 21, 14, 21, "R")
    _rect(g, 13, 22, 15, 27, "R")
    _rect(g, 14, 28, 14, 29, "R")
    _px(g, [(15, 23), (15, 25), (15, 27)], "r")
    # Cuello
    _rect(g, 12, 18, 16, 20, "S")
    _px(g, [(12, 19), (16, 19)], "s")
    # Orejas
    _rect(g, 6, 10, 7, 13, "S")
    _rect(g, 21, 10, 22, 13, "S")
    _px(g, [(6, 11), (22, 11)], "s")
    # Cabeza
    _ellipse(g, 14, 10.5, 7.2, 8.2, "S")
    # Pelo: canoso a los costados y ralo arriba
    _rect(g, 9, 2, 19, 3, "H")
    _px(g, [(8, 3), (20, 3), (10, 4), (12, 4), (15, 4), (18, 4)], "H")
    _px(g, [(11, 3), (14, 3), (17, 3)], "h")
    for y in range(4, 11):
        _px(g, [(7, y), (21, y)], "H")
    _px(g, [(8, 4), (8, 5), (20, 4), (20, 5), (6, 7), (6, 8), (22, 7), (22, 8)], "H")
    _px(g, [(7, 9), (21, 9), (7, 10), (21, 10)], "h")
    # Cejas tupidas
    _rect(g, 9, 7, 12, 7, "h")
    _rect(g, 16, 7, 19, 7, "h")
    # Anteojos grandes de marco oscuro
    for x0 in (8, 15):
        _rect(g, x0, 8, x0 + 5, 12, "G")
        _rect(g, x0 + 1, 9, x0 + 4, 11, "L")
    _px(g, [(14, 9)], "G")
    _px(g, [(7, 9), (21, 9)], "G")
    _px(g, [(10, 10), (11, 10), (17, 10), (18, 10)], "E")
    # Nariz y mejillas
    _px(g, [(14, 12), (14, 13), (13, 14), (15, 14)], "s")
    _px(g, [(9, 14), (19, 14)], "s")
    # Sonrisa
    _rect(g, 11, 16, 17, 16, "M")
    _px(g, [(10, 15), (18, 15)], "M")
    _px(g, [(12, 17), (13, 17), (14, 17), (15, 17), (16, 17)], "s")
    # Mate: calabaza, yerba y bombilla que llega a la boca
    _ellipse(g, 25.5, 26, 3.6, 4.2, "C")
    _ellipse(g, 26.5, 27, 2.2, 3.0, "c", only_empty=False)
    _ellipse(g, 25.5, 25.5, 2.4, 2.8, "C")
    _rect(g, 23, 21, 28, 22, "C")
    _rect(g, 24, 21, 27, 21, "Y")
    _px(g, [(25, 20), (26, 20)], "Y")
    for x, y in [(24, 20), (23, 19), (22, 18), (21, 17), (20, 17), (19, 16), (18, 16)]:
        _px(g, [(x, y)], "P")
    # Mano que sostiene el mate
    _rect(g, 21, 25, 23, 28, "S")
    _px(g, [(21, 28), (22, 28), (21, 26)], "s")
    return _outline(g)


def pixel_svg(scale: int = 6, title: str = "Warrencito tomando mate") -> str:
    g = build_grid()
    rects = []
    for y, row in enumerate(g):
        x = 0
        while x < SIZE:
            c = row[x]
            if c == ".":
                x += 1
                continue
            run = 1
            while x + run < SIZE and row[x + run] == c:
                run += 1
            rects.append(f'<rect x="{x}" y="{y}" width="{run}" height="1" fill="{PALETTE[c]}"/>')
            x += run
    px = SIZE * scale
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {SIZE} {SIZE}" width="{px}" height="{px}" '
            f'shape-rendering="crispEdges" role="img" aria-label="{title}"><title>{title}</title>'
            + "".join(rects) + "</svg>")


def pixel_png(scale: int = 4) -> bytes:
    from PIL import Image

    g = build_grid()
    img = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    for y, row in enumerate(g):
        for x, c in enumerate(row):
            if c != ".":
                h = PALETTE[c].lstrip("#")
                img.putpixel((x, y), tuple(int(h[i:i + 2], 16) for i in (0, 2, 4)) + (255,))
    img = img.resize((SIZE * scale, SIZE * scale), Image.NEAREST)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()
