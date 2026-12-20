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
from typing import Dict, List, Tuple  # noqa: F401

from .layout import PAD, Layout, camera_distance, CAMERA_ELEVATION

#: Side of the cells of the spatial grids (metres): a point looks only at the buildings and the
#: path segments of its cell, so a site of 100 buildings costs about what a house does.
CELL = 16.0
#: Farther than this from every pad the zones no longer change (the largest smoothstep edge of
#: Layout is 9 m): pad_distance answers FAR without looking.
PAD_REACH = 12.0
FAR = 50.0
#: Farther than this from every path segment nothing looks at the distance (forest_belt: 2 m).
PATH_REACH = 4.0


def _cells(x0, y0, x1, y1):
    for i in range(int(math.floor(x0 / CELL)), int(math.floor(x1 / CELL)) + 1):
        for j in range(int(math.floor(y0 / CELL)), int(math.floor(y1 / CELL)) + 1):
            yield i, j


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
        # the grid of the buildings: each in the cells its pad + PAD_REACH covers
        self.grid: Dict[Tuple[int, int], List[int]] = {}
        for k, (b, lay) in enumerate(self.parts):
            px0, py0, px1, py1 = lay.pad
            pts = [b.to_world(x, y) for x, y in ((px0, py0), (px1, py0), (px1, py1), (px0, py1))]
            xs, ys = [p[0] for p in pts], [p[1] for p in pts]
            for c in _cells(min(xs) - PAD_REACH, min(ys) - PAD_REACH, max(xs) + PAD_REACH, max(ys) + PAD_REACH):
                self.grid.setdefault(c, []).append(k)
        self.paths = [p for p in (self._site_path(b, lay) for b, lay in self.parts) if len(p) > 1] \
            if terrain.path else []
        # the grid of the path segments
        self.segments = [(a, b) for path in self.paths for a, b in zip(path, path[1:])]
        self.path_grid: Dict[Tuple[int, int], List[int]] = {}
        for k, ((ax, ay), (bx, by)) in enumerate(self.segments):
            for c in _cells(min(ax, bx) - PATH_REACH, min(ay, by) - PATH_REACH,
                            max(ax, bx) + PATH_REACH, max(ay, by) + PATH_REACH):
                self.path_grid.setdefault(c, []).append(k)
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
            if any(o is not b and ol.pad_distance(*o.to_local(x, y)) < 0.8 for o, ol in self._near(x, y)):
                break
            out.append((x, y))
        return out

    def _near(self, x: float, y: float):
        """The (building, layout) whose pad is within PAD_REACH of (x, y) (maybe a few more)."""
        cell = (int(math.floor(x / CELL)), int(math.floor(y / CELL)))
        return [self.parts[k] for k in self.grid.get(cell, ())]

    def pad_distance(self, x: float, y: float) -> float:
        """Metres to the nearest pad; FAR when no pad is within PAD_REACH (nothing of the
        ground changes farther than that)."""
        near = self._near(x, y)
        if not near:
            return FAR
        return min(min(lay.pad_distance(*b.to_local(x, y)) for b, lay in near), FAR)

    def inside_house(self, x: float, y: float, margin: float = 0.2) -> bool:
        return any(lay.inside_house(*b.to_local(x, y), margin=margin) for b, lay in self._near(x, y))

    def path_distance(self, x: float, y: float) -> float:
        """Metres to the nearest path; FAR when none is within PATH_REACH."""
        cell = (int(math.floor(x / CELL)), int(math.floor(y / CELL)))
        best = FAR
        for k in self.path_grid.get(cell, ()):
            (ax, ay), (bx, by) = self.segments[k]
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
                if any(o is not b and ol.pad_distance(*o.to_local(x, y)) < 0.3 for o, ol in self._near(x, y)):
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
