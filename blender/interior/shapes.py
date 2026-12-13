"""The shape of every piece of furniture: a few boxes (pure Python, no bpy).

Low-poly and stylised, like the rest of the house: a bed is a frame, a mattress, a duvet, the
pillows and a headboard. Blender (blender/interior/furniture.py) and the 3D view of the web
(web/builder/furniture.js, the same boxes: web/tests/fixtures/furniture.json keeps both equal)
build them from here.

``boxes(type, width, depth, height)`` -> ``[(material, (x0, y0, z0), (x1, y1, z1)), ...]`` in
the frame of the piece: x along its front (-width/2 .. width/2), y from its back (-depth/2) to
its front (+depth/2), z up from the floor. A few parts stand outside the footprint on purpose
(the chair of a desk, in the free space in front of it).

The materials are keys of ``MATERIALS``: the Blender palette has one material per key
(blender/materials/palette.py) and the web one per key (web/builder/textures.js).
"""

from __future__ import annotations

import math
from typing import List, Tuple

Box = Tuple[str, Tuple[float, float, float], Tuple[float, float, float]]

#: material key -> (Blender palette key, flat colour sRGB hex for the web view)
MATERIALS = {
    "wood": ("FURNITURE", "#a87a50"),
    "dark_wood": ("FRAME", "#5d4532"),
    "fabric": ("FABRIC", "#7d8f9e"),
    "cushion": ("CUSHION", "#c9b48f"),
    "linen": ("LINEN", "#ece6da"),
    "ceramic": ("CERAMIC", "#f1efea"),
    "metal": ("METAL", "#9aa0a6"),
    "top": ("COUNTERTOP", "#d9d3c7"),
    "dark": ("SCREEN", "#2b2d31"),
    "glass": ("GLASS", "#a9cde0"),
    "paint": ("CAR_PAINT", "#9c3b30"),
    "pot": ("POT", "#b5653e"),
    "leaf": ("FOLIAGE", "#4f7a3a"),
}


def _r(v: float) -> float:
    return round(float(v), 4)


def _n(v: float) -> int:
    """floor, the same in JavaScript (Math.floor(v + 1e-9))."""
    return int(math.floor(v + 1e-9))


class _B:
    def __init__(self):
        self.out: List[Box] = []

    def box(self, mat, x0, y0, z0, x1, y1, z1):
        if x1 - x0 > 1e-6 and y1 - y0 > 1e-6 and z1 - z0 > 1e-6:
            self.out.append((mat, (_r(x0), _r(y0), _r(z0)), (_r(x1), _r(y1), _r(z1))))

    def legs(self, mat, x0, y0, x1, y1, z1, s=0.05):
        for x in (x0, x1 - s):
            for y in (y0, y1 - s):
                self.box(mat, x, y, 0.0, x + s, y + s, z1)

    def chair(self, cx, cy, facing, mat="wood"):
        """A chair centred on (cx, cy) that faces +y (facing 1) or -y (facing -1)."""
        s = 0.21
        self.legs(mat, cx - s, cy - s, cx + s, cy + s, 0.43, 0.04)
        self.box(mat, cx - s, cy - s, 0.43, cx + s, cy + s, 0.47)
        back = cy - facing * s
        self.box(mat, cx - s, min(back, back + facing * 0.05), 0.47, cx + s,
                 max(back, back + facing * 0.05), 0.9)


def boxes(type_: str, w: float, d: float, h: float) -> List[Box]:
    w, d, h = float(w), float(d), float(h)
    x0, x1, y0, y1 = -w / 2, w / 2, -d / 2, d / 2
    b = _B()
    if type_ in ("bed", "bed_single"):
        frame = min(0.3, h * 0.55)
        b.box("wood", x0, y0, 0.0, x1, y1, frame)
        b.box("linen", x0 + 0.04, y0 + 0.06, frame, x1 - 0.04, y1 - 0.04, h - 0.04)
        b.box("fabric", x0 + 0.02, y0 + min(0.62, d * 0.32), h - 0.12, x1 - 0.02, y1 - 0.02, h)
        n = 2 if w >= 1.2 else 1
        pw = (w - 0.2 - 0.1 * (n - 1)) / n
        for i in range(n):
            px = x0 + 0.1 + i * (pw + 0.1)
            b.box("cushion", px, y0 + 0.12, h - 0.04, px + pw, y0 + 0.5, h + 0.1)
        b.box("dark_wood", x0, y0, 0.0, x1, y0 + 0.06, max(h + 0.35, 0.95))
    elif type_ in ("nightstand", "sideboard"):
        b.box("wood", x0 + 0.02, y0, 0.08, x1 - 0.02, y1 - 0.02, h - 0.03)
        b.legs("dark_wood", x0 + 0.02, y0, x1 - 0.02, y1 - 0.02, 0.08, 0.04)
        b.box("dark_wood", x0, y0, h - 0.03, x1, y1, h)
        b.box("metal", -0.06, y1 - 0.02, h - 0.16, 0.06, y1, h - 0.13)
    elif type_ == "wardrobe":
        b.box("wood", x0, y0, 0.0, x1, y1 - 0.02, h)
        b.box("dark_wood", x0 + 0.03, y1 - 0.02, 0.05, -0.005, y1, h - 0.05)
        b.box("dark_wood", 0.005, y1 - 0.02, 0.05, x1 - 0.03, y1, h - 0.05)
        b.box("metal", -0.05, y1, h * 0.45, -0.03, y1 + 0.02, h * 0.6)
        b.box("metal", 0.03, y1, h * 0.45, 0.05, y1 + 0.02, h * 0.6)
    elif type_ == "desk":
        b.box("wood", x0, y0, h - 0.04, x1, y1, h)
        b.legs("dark_wood", x0 + 0.02, y0 + 0.02, x1 - 0.02, y1 - 0.02, h - 0.04)
        b.box("wood", x1 - 0.42, y0 + 0.02, h - 0.2, x1 - 0.04, y1 - 0.04, h - 0.04)
        b.chair(0.0, y1 + 0.18, -1)
    elif type_ in ("bookshelf", "shelf"):
        side = "wood" if type_ == "bookshelf" else "metal"
        b.box(side, x0, y0, 0.0, x0 + 0.03, y1, h)
        b.box(side, x1 - 0.03, y0, 0.0, x1, y1, h)
        b.box("dark_wood" if type_ == "bookshelf" else "metal", x0 + 0.03, y0, 0.0, x1 - 0.03, y0 + 0.02, h)
        n = 5
        for i in range(n + 1):
            z = 0.05 + i * (h - 0.08) / n
            b.box("wood", x0 + 0.03, y0, z, x1 - 0.03, y1, z + 0.025)
            if i < n:
                # books (or boxes on a shelf) on every board, of a few widths
                gap = (h - 0.08) / n
                fill = x0 + 0.05
                k = 0
                while fill < x1 - 0.12:
                    bw = (0.05, 0.09, 0.07, 0.12)[(i + k) % 4] * (3.0 if type_ == "shelf" else 1.0)
                    top = z + 0.025 + gap * (0.72 if (i + k) % 3 else 0.6)
                    b.box("fabric" if (i + k) % 2 else "cushion", fill, y0 + 0.04, z + 0.025,
                          min(fill + bw, x1 - 0.05), y1 - 0.03, min(top, z + gap - 0.02))
                    fill += bw + (0.01 if type_ == "bookshelf" else 0.08)
                    k += 1
    elif type_ in ("sofa", "armchair"):
        arm = min(0.18, w * 0.2)
        b.box("dark_wood", x0 + 0.05, y0 + 0.05, 0.0, x1 - 0.05, y1 - 0.05, 0.1)
        b.box("fabric", x0, y0, 0.1, x1, y1, 0.42)
        b.box("fabric", x0, y0, 0.42, x1, y0 + 0.22, h)
        b.box("fabric", x0, y0, 0.42, x0 + arm, y1, 0.62)
        b.box("fabric", x1 - arm, y0, 0.42, x1, y1, 0.62)
        n = max(1, _n((w - 2 * arm) / 0.62))
        cw = (w - 2 * arm) / n
        for i in range(n):
            cx = x0 + arm + i * cw
            b.box("cushion", cx + 0.01, y0 + 0.22, 0.42, cx + cw - 0.01, y1 - 0.02, 0.5)
    elif type_ == "coffee_table":
        b.box("wood", x0, y0, h - 0.04, x1, y1, h)
        b.legs("dark_wood", x0 + 0.03, y0 + 0.03, x1 - 0.03, y1 - 0.03, h - 0.04)
        b.box("dark_wood", x0 + 0.05, y0 + 0.05, 0.1, x1 - 0.05, y1 - 0.05, 0.12)
    elif type_ == "tv_unit":
        b.box("wood", x0, y0, 0.0, x1, y1, h)
        sw = min(1.2, w * 0.75)
        b.box("dark", -0.12, -0.08, h, 0.12, 0.08, h + 0.08)
        b.box("dark", -sw / 2, -0.04, h + 0.08, sw / 2, 0.0, h + 0.08 + sw * 0.56)
    elif type_ == "dining_table":
        seats = 0.55 if d > 1.4 else 0.0
        td = d - 2 * seats
        b.box("wood", x0, -td / 2, h - 0.04, x1, td / 2, h)
        b.legs("dark_wood", x0 + 0.05, -td / 2 + 0.05, x1 - 0.05, td / 2 - 0.05, h - 0.04, 0.07)
        if seats:
            n = max(1, _n(w / 0.6))
            for i in range(n):
                cx = x0 + (i + 0.5) * w / n
                b.chair(cx, -td / 2 - 0.27, 1)
                b.chair(cx, td / 2 + 0.27, -1)
    elif type_ in ("counter", "sink", "stove", "island"):
        body = "metal" if type_ == "stove" else "wood"
        b.box("dark", x0 + 0.02, y0, 0.0, x1 - 0.02, y1 - 0.06, 0.1)
        b.box(body, x0, y0, 0.1, x1, y1 - 0.02, h - 0.04)
        over = 0.25 if type_ == "island" else 0.02
        b.box("top", x0, y0, h - 0.04, x1, y1 + over, h)
        if type_ != "stove":  # the doors of the cabinets: a seam every 0.6 m
            n = max(1, _n(w / 0.6 + 0.5))
            for i in range(1, n):
                sx = x0 + i * w / n
                b.box("dark_wood", sx - 0.004, y1 - 0.025, 0.14, sx + 0.004, y1 - 0.015, h - 0.08)
        if type_ == "sink":
            b.box("metal", -0.3, -0.18, h, 0.3, 0.2, h + 0.006)
            b.box("metal", -0.02, y0 + 0.04, h, 0.02, y0 + 0.08, h + 0.3)
            b.box("metal", -0.02, y0 + 0.04, h + 0.26, 0.02, y0 + 0.24, h + 0.3)
        if type_ == "stove":
            for bx in (-0.13, 0.13):
                for by in (-0.12, 0.12):
                    b.box("dark", bx - 0.09, by - 0.09, h, bx + 0.09, by + 0.09, h + 0.012)
            b.box("dark", x0 + 0.06, y1 - 0.02, 0.18, x1 - 0.06, y1, h - 0.14)
    elif type_ == "fridge":
        b.box("ceramic", x0, y0, 0.0, x1, y1 - 0.02, h)
        b.box("metal", x0 + 0.02, y1 - 0.02, h * 0.62, x1 - 0.02, y1 - 0.01, h * 0.62 + 0.01)
        b.box("metal", x1 - 0.1, y1 - 0.01, h * 0.66, x1 - 0.07, y1 + 0.03, h * 0.9)
        b.box("metal", x1 - 0.1, y1 - 0.01, h * 0.35, x1 - 0.07, y1 + 0.03, h * 0.55)
    elif type_ == "toilet":
        b.box("ceramic", x0, y0, 0.3, x1, y0 + 0.18, h)
        b.box("ceramic", x0 + 0.04, y0 + 0.15, 0.0, x1 - 0.04, y1 - 0.08, 0.38)
        b.box("ceramic", x0 + 0.02, y0 + 0.16, 0.38, x1 - 0.02, y1, 0.42)
    elif type_ == "washbasin":
        b.box("wood", x0 + 0.03, y0, 0.0, x1 - 0.03, y1 - 0.04, h - 0.08)
        b.box("ceramic", x0, y0, h - 0.08, x1, y1, h)
        b.box("metal", -0.02, y0 + 0.03, h, 0.02, y0 + 0.07, h + 0.2)
        b.box("glass", x0 + 0.05, y0, h + 0.3, x1 - 0.05, y0 + 0.02, min(h + 1.0, 2.0))
    elif type_ == "shower":
        b.box("ceramic", x0, y0, 0.0, x1, y1, 0.06)
        b.box("glass", x0, y1 - 0.02, 0.06, x1, y1, h)
        b.box("glass", x1 - 0.02, y0, 0.06, x1, y1, h)
        b.box("metal", -0.02, y0, h - 0.25, 0.02, y0 + 0.25, h - 0.21)
        b.box("metal", -0.1, y0 + 0.16, h - 0.27, 0.1, y0 + 0.3, h - 0.25)
    elif type_ == "bathtub":
        r = 0.08
        b.box("ceramic", x0, y0, 0.0, x1, y1, 0.12)
        b.box("ceramic", x0, y0, 0.12, x1, y0 + r, h)
        b.box("ceramic", x0, y1 - r, 0.12, x1, y1, h)
        b.box("ceramic", x0, y0 + r, 0.12, x0 + r, y1 - r, h)
        b.box("ceramic", x1 - r, y0 + r, 0.12, x1, y1 - r, h)
        b.box("glass", x0 + r, y0 + r, 0.12, x1 - r, y1 - r, h * 0.7)
        b.box("metal", x0 + r, -0.02, h - 0.02, x0 + r + 0.15, 0.02, h + 0.06)
    elif type_ == "bench":
        b.box("wood", x0, y0, h - 0.05, x1, y1, h)
        b.legs("dark_wood", x0 + 0.04, y0 + 0.03, x1 - 0.04, y1 - 0.03, h - 0.05)
    elif type_ == "coat_rack":
        b.box("dark_wood", x0, y0, h - 0.6, x1, y0 + 0.03, h - 0.5)
        b.box("wood", x0, y0, h - 0.62, x1, y0 + 0.02, h - 0.02)
        n = max(2, _n(w / 0.15))
        for i in range(n):
            hx = x0 + (i + 0.5) * w / n
            b.box("metal", hx - 0.01, y0 + 0.02, h - 0.48, hx + 0.01, y0 + 0.1, h - 0.46)
        b.box("dark_wood", x0 + 0.02, y0, 0.0, x1 - 0.02, y1, 0.04)
        b.box("fabric", x0 + 0.08, y0 + 0.04, h - 1.1, x0 + 0.08 + min(0.3, w * 0.4), y0 + 0.2, h - 0.48)
    elif type_ == "plant":
        pr = min(w, d) * 0.32
        b.box("pot", -pr, -pr, 0.0, pr, pr, h * 0.32)
        b.box("leaf", -w / 2, -d / 2, h * 0.32, w / 2, d / 2, h * 0.75)
        b.box("leaf", -w * 0.32, -d * 0.32, h * 0.75, w * 0.32, d * 0.32, h)
    elif type_ == "car":
        wheel = 0.33
        b.box("paint", x0, y0 + 0.05, wheel * 0.7, x1, y1 - 0.05, h * 0.55)
        b.box("paint", x0 + 0.12, -d * 0.24, h * 0.55, x1 - 0.12, d * 0.18, h)
        b.box("dark", x0 + 0.1, -d * 0.24 + 0.05, h * 0.58, x1 - 0.1, d * 0.18 - 0.05, h * 0.94)
        for wy in (y0 + 0.75, y1 - 0.8):
            for wx in (x0, x1 - 0.22):
                b.box("dark", wx, wy - wheel, 0.0, wx + 0.22, wy + wheel, wheel * 2)
        b.box("ceramic", x0 + 0.15, y1 - 0.06, h * 0.4, x0 + 0.45, y1 - 0.02, h * 0.5)
        b.box("ceramic", x1 - 0.45, y1 - 0.06, h * 0.4, x1 - 0.15, y1 - 0.02, h * 0.5)
    elif type_ == "workbench":
        b.box("wood", x0, y0, h - 0.05, x1, y1, h)
        b.legs("dark_wood", x0 + 0.02, y0 + 0.02, x1 - 0.02, y1 - 0.02, h - 0.05, 0.06)
        b.box("wood", x0 + 0.05, y0 + 0.05, 0.15, x1 - 0.05, y1 - 0.05, 0.18)
        b.box("dark_wood", x0, y0, h, x1, y0 + 0.02, h + 0.7)
        for i, tx in enumerate((x0 + 0.2, x0 + 0.45, x0 + 0.7)):
            b.box("metal", tx, y0 + 0.02, h + 0.3 + 0.08 * i, tx + 0.04, y0 + 0.05, h + 0.55)
    else:  # an unknown type: a plain block
        b.box("wood", x0, y0, 0.0, x1, y1, h)
    return b.out


def rotate(box: Box, rotation: int, cx: float, cy: float, base: float = 0.0) -> Box:
    """A box of a piece in the world: turned ``rotation`` degrees (a multiple of 90)
    counter-clockwise about its centre, the centre at (cx, cy), the floor at ``base``."""
    mat, (x0, y0, z0), (x1, y1, z1) = box
    r = int(rotation) % 360
    corners = [(x0, y0), (x1, y1)]
    if r == 90:
        corners = [(-y, x) for x, y in corners]
    elif r == 180:
        corners = [(-x, -y) for x, y in corners]
    elif r == 270:
        corners = [(y, -x) for x, y in corners]
    (ax, ay), (bx, by) = corners
    return (mat, (_r(cx + min(ax, bx)), _r(cy + min(ay, by)), _r(base + z0)),
            (_r(cx + max(ax, bx)), _r(cy + max(ay, by)), _r(base + z1)))
