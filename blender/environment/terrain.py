"""Terrain (README section 14): ``Terrain(size=50, resolution=64)`` around the house.

* a grid of ``size`` x ``size`` metres and ``resolution`` cells per side, with
  gentle hills (``relief``), flat under the house and fading out at the edges;
* the zones of :mod:`.layout` written on its vertices (``aig_grass``,
  ``aig_near``, ``aig_path``, ``aig_rocky``, ``aig_forest``) for the grass of
  :mod:`.vegetation` and the ground material;
* the path from the front door: a ribbon of earth that follows the ground;
* a large flat ground around it, so the land reaches the horizon.

The heights come from :meth:`Layout.height`, pure Python: the props stand on the
same ground. Rebuilding the terrain never touches the house
(:func:`blender.geometry.generator.generate_environment`).
"""

from __future__ import annotations

import math
from typing import List, Optional

import bmesh
import bpy
from mathutils import Vector

from ..geometry import common
from ..materials import palette
from .layout import PATH_WIDTH, Layout

#: Names of the vertex attributes and the Layout method each one samples.
ZONES = (
    ("aig_grass", "grass"),
    ("aig_near", "near_house"),
    ("aig_path", "path_mask"),
    ("aig_rocky", "rocky"),
    ("aig_forest", "forest"),
)


def build_terrain(
    house,
    coll: Optional["bpy.types.Collection"] = None,
    material: str = "GRASS",
    layout: Optional[Layout] = None,
) -> "bpy.types.Object":
    coll = coll or common.get_subcollection("Environment")
    layout = layout or Layout(house)
    cells = int(house.terrain.resolution)
    half = layout.half
    cx, cy = layout.centre

    bm = bmesh.new()
    bmesh.ops.create_grid(bm, x_segments=cells, y_segments=cells, size=half)
    bmesh.ops.translate(bm, vec=Vector((cx, cy, 0.0)), verts=bm.verts)
    for vert in bm.verts:
        vert.co.z = layout.height(vert.co.x, vert.co.y)

    obj = common.new_mesh_object("AIG_terrain", bm, coll)
    mesh = obj.data
    coords = [(v.co.x, v.co.y) for v in mesh.vertices]
    for name, method in ZONES:
        sample = getattr(layout, method)
        attr = mesh.attributes.new(name, "FLOAT", "POINT")
        attr.data.foreach_set("value", [float(sample(x, y)) for x, y in coords])
    palette.assign(obj, material)
    for poly in mesh.polygons:
        poly.use_smooth = True
    obj["aig_type"] = "terrain"
    obj["aig_size"] = 2.0 * half
    obj["aig_resolution"] = cells
    return obj


def build_far_ground(house, coll=None, layout: Optional[Layout] = None) -> "bpy.types.Object":
    """A wide flat ground just under the edge of the terrain, up to the horizon."""
    coll = coll or common.get_subcollection("Environment")
    layout = layout or Layout(house)
    cx, cy = layout.centre
    bm = bmesh.new()
    bmesh.ops.create_grid(bm, x_segments=1, y_segments=1, size=max(300.0, layout.half * 12.0))
    bmesh.ops.translate(bm, vec=Vector((cx, cy, -0.03)), verts=bm.verts)
    obj = common.new_mesh_object("AIG_terrain_far", bm, coll)
    palette.assign(obj, "GRASS")
    obj["aig_type"] = "terrain_far"
    return obj


def path_outline(layout: Layout, step: float = 0.5) -> List[List[Vector]]:
    """Cross sections of the path ribbon: every ``step`` m, 5 points across."""
    points = layout.path
    if len(points) < 2:
        return []
    # resample the polyline at a regular step
    pts = [Vector((x, y, 0.0)) for x, y in points]
    walked = [0.0]
    for a, b in zip(pts, pts[1:]):
        walked.append(walked[-1] + (b - a).length)
    samples, j = [], 0
    for k in range(int(walked[-1] / step) + 1):
        d = k * step
        while j < len(pts) - 2 and walked[j + 1] < d:
            j += 1
        span = (walked[j + 1] - walked[j]) or 1e-9
        samples.append(pts[j].lerp(pts[j + 1], min(1.0, (d - walked[j]) / span)))
    rows = []
    for index, centre in enumerate(samples):
        ahead = samples[min(index + 1, len(samples) - 1)] - samples[max(index - 1, 0)]
        ahead = ahead.normalized() if ahead.length > 1e-6 else Vector((1.0, 0.0, 0.0))
        side = Vector((-ahead.y, ahead.x, 0.0))
        row = []
        for across in (-1.0, -0.5, 0.0, 0.5, 1.0):
            # wobbly edges: the width breathes along the path
            wobble = 1.0 + 0.12 * math.sin(index * 1.7 + across * 2.0) + 0.08 * math.sin(index * 0.6)
            p = centre + side * (across * PATH_WIDTH / 2.0 * wobble)
            p.z = layout.height(p.x, p.y) + 0.03
            row.append(p)
        rows.append(row)
    return rows


def build_path(house, coll=None, layout: Optional[Layout] = None) -> Optional["bpy.types.Object"]:
    """The path from the front door, a ribbon of earth on the terrain (None without one)."""
    coll = coll or common.get_subcollection("Environment")
    layout = layout or Layout(house)
    rows = path_outline(layout)
    if len(rows) < 2:
        return None
    bm = bmesh.new()
    grid = [[bm.verts.new(p) for p in row] for row in rows]
    for before, after in zip(grid, grid[1:]):
        for i in range(len(before) - 1):
            bm.faces.new((before[i], before[i + 1], after[i + 1], after[i]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    for face in bm.faces:
        if face.normal.z < 0:
            face.normal_flip()
    obj = common.new_mesh_object("AIG_path", bm, coll)
    palette.assign(obj, "GROUND")
    for poly in obj.data.polygons:
        poly.use_smooth = True
    obj["aig_type"] = "path"
    obj["aig_length"] = float(sum((b[2] - a[2]).length for a, b in zip(rows, rows[1:])))
    return obj
