"""The ground of a site of many buildings (docs/MULTI_BUILDING.md), in pure Python (no bpy).

:class:`SiteLayout` is a :class:`~.layout.Layout` of a whole :class:`~..model.siteplan.SitePlan`:
the same zones, heights, trees, rocks and grass, but a flat pad under every building (each one
turned with its building), one path from the front door of each building (it ends at the edge of
the terrain or before another building's pad), and the trees, rocks and bushes keep clear of every
building. Coordinates are the site's. The terrain, the vegetation and the web view use it exactly
as they use the Layout of one house.
"""

from __future__ import annotations

import copy
import math
from typing import Dict, List, Tuple

from .layout import PAD, Layout, camera_distance, CAMERA_ELEVATION


class SiteLayout(Layout):
    def __init__(self, plan):
        ground = plan.ground
        if ground is None:
            raise ValueError("a site of one building is a house: use Layout(house)")
        terrain = ground.terrain
        self.plan = plan
        self.house = ground  # the ground has terrain, tree_count, seed... like a house
        self.seed = int(ground.seed)
        self.relief = float(terrain.relief)
        self.margin = float(ground.terrain_margin)
        x0, y0, x1, y1 = plan.bounds()
        self.footprint = (x0, y0, x1, y1)
        self.centre = ((x0 + x1) / 2.0, (y0 + y1) / 2.0)
        self.pad = (x0 - PAD, y0 - PAD, x1 + PAD, y1 + PAD)
        self.half = max(float(terrain.size), max(x1 - x0, y1 - y0) + 2 * self.margin) / 2.0
        self.garden = min(self.half - 1.0, max(x1 - x0, y1 - y0) / 2.0 + PAD + self.margin + 3.0)
        self.door = None
        # each building's own layout (its coordinates), on a terrain wide enough for its path
        self.parts: List[Tuple[object, Layout]] = []
        for b in plan.buildings:
            h = copy.copy(b.house)
            h.terrain = copy.copy(terrain)
            h.terrain.size = 400.0
            h.terrain.trees = []
            h.terrain_margin = self.margin
            self.parts.append((b, Layout(h)))
        self.paths = [p for p in (self._site_path(b, lay) for b, lay in self.parts) if len(p) > 1] \
            if terrain.path else []
        self.path = self.paths[0] if self.paths else []
        radius = max(math.hypot(x1 - x0, y1 - y0) / 2.0 + 4.0, 6.0)
        distance = camera_distance(radius, aspect=1.0)
        elevation = math.radians(CAMERA_ELEVATION)
        self.orbit_radius = distance * math.cos(elevation)
        self.orbit_height = distance * math.sin(elevation)

    # -- the buildings -----------------------------------------------------------------------------
    def _site_path(self, b, lay: Layout) -> List[Tuple[float, float]]:
        """The building's path in site coordinates, to the edge of the terrain or until it comes
        near another building."""
        out = []
        for px, py in lay.path:
            x, y = b.to_world(px, py)
            if max(abs(x - self.centre[0]), abs(y - self.centre[1])) > self.half - 0.5:
                break
            if any(o is not b and ol.pad_distance(*o.to_local(x, y)) < 0.8 for o, ol in self.parts):
                break
            out.append((x, y))
        return out

    def pad_distance(self, x: float, y: float) -> float:
        return min(lay.pad_distance(*b.to_local(x, y)) for b, lay in self.parts)

    def inside_house(self, x: float, y: float, margin: float = 0.2) -> bool:
        return any(lay.inside_house(*b.to_local(x, y), margin=margin) for b, lay in self.parts)

    def path_distance(self, x: float, y: float) -> float:
        best = math.inf
        for path in self.paths:
            for (ax, ay), (bx, by) in zip(path, path[1:]):
                vx, vy = bx - ax, by - ay
                length2 = vx * vx + vy * vy or 1e-9
                t = min(1.0, max(0.0, ((x - ax) * vx + (y - ay) * vy) / length2))
                best = min(best, math.hypot(x - ax - t * vx, y - ay - t * vy))
        return best

    # a site has no single front view to keep clear
    def _in_view(self, x: float, y: float) -> bool:
        return False

    def hides_house(self, x: float, y: float, kind: str, scale: float) -> bool:
        return False

    # -- props -------------------------------------------------------------------------------------
    def bushes(self) -> List[Dict]:
        out = []
        for b, lay in self.parts:
            for p in lay.bushes():
                x, y = b.to_world(p["x"], p["y"])
                if self.path and self.path_distance(x, y) < 1.2:
                    continue
                if any(o is not b and ol.pad_distance(*o.to_local(x, y)) < 0.3 for o, ol in self.parts):
                    continue
                out.append(dict(p, x=x, y=y, z=self.height(x, y),
                                rotation=p["rotation"] + math.radians(float(b.rotation))))
        return out

    def path_stones(self) -> List[Dict]:
        out, keep = [], self.path
        try:
            for path in self.paths:
                self.path = path
                out.extend(Layout.path_stones(self))
        finally:
            self.path = keep
        return out

    def pads(self) -> List[Dict]:
        """The flat pad under each building: its centre, size and rotation (site coordinates)."""
        out = []
        for b, lay in self.parts:
            x0, y0, x1, y1 = lay.pad
            cx, cy = b.to_world((x0 + x1) / 2.0, (y0 + y1) / 2.0)
            out.append({"id": b.id, "x": cx, "y": cy, "width": x1 - x0, "depth": y1 - y0,
                        "rotation": float(b.rotation)})
        return out
