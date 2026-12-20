"""Where the houses, trees and decorative elements of a site go (README section 24): pure
Python, no bpy (blender/geometry/site.py builds the site in Blender; tests/test_site.py).

A site is a list of placements ``(house, x, y, rotation degrees)``: the house model stays one
house; nothing of this is stored in it.
"""

from __future__ import annotations

import hashlib
import json
import math
import random
from typing import Dict, List, Optional, Sequence, Tuple

Placement = Tuple[object, float, float, float]  # (house, x, y, rotation degrees)


# ---------------------------------------------------------------------------------------------


def key(house) -> str:
    """The cache key of a house: a hash of its canonical JSON."""
    return hashlib.sha1(json.dumps(house.to_dict(), sort_keys=True).encode()).hexdigest()[:12]


def placements(houses: Sequence, n: int, spacing: float = 32.0, seed: int = 0) -> List[Placement]:
    """``n`` placements on a square grid ``spacing`` metres apart (centre on the origin), cycling
    through ``houses``, each turned by a multiple of 90 degrees (seeded)."""
    rng = random.Random(seed)
    side = max(1, math.ceil(math.sqrt(n)))
    out = []
    for i in range(n):
        gx, gy = i % side, i // side
        x = (gx - (side - 1) / 2.0) * spacing
        y = (gy - (side - 1) / 2.0) * spacing
        out.append((houses[i % len(houses)], x, y, 90.0 * rng.randrange(4)))
    return out


def footprint_radius(house) -> float:
    x0, y0, x1, y1 = house.footprint()
    return math.hypot(x1 - x0, y1 - y0) / 2.0


def scatter(count: int, kinds: Sequence[str], places: Sequence[Placement], margin: float = 3.0,
            seed: int = 0, extent: Optional[float] = None) -> List[Dict]:
    """``count`` props of ``kinds`` scattered over the site, none on a house (its footprint
    circle + ``margin``): dicts like environment.layout props (x, y, z, kind, scale, rotation,
    tint)."""
    rng = random.Random(seed)
    if extent is None:
        far = max((max(abs(x), abs(y)) + footprint_radius(h) for h, x, y, _ in places), default=20.0)
        extent = far + 12.0
    blocked = [(x, y, footprint_radius(h) + margin) for h, x, y, _ in places]
    out = []
    tries = 0
    while len(out) < count and tries < count * 30:
        tries += 1
        x, y = rng.uniform(-extent, extent), rng.uniform(-extent, extent)
        if any(math.hypot(x - bx, y - by) < r for bx, by, r in blocked):
            continue
        kind = kinds[rng.randrange(len(kinds))]
        out.append({"x": x, "y": y, "z": 0.0, "kind": kind, "scale": rng.uniform(0.75, 1.25),
                    "rotation": rng.uniform(0.0, math.tau), "tint": rng.random()})
    return out


def lod_split(places: Sequence[Placement], camera: Tuple[float, float, float], lod: float) -> List[bool]:
    """For each placement: True = full detail (within ``lod`` metres of the camera)."""
    cx, cy, cz = camera
    return [math.dist((x, y, 0.0), (cx, cy, cz)) <= lod for _, x, y, _ in places]


