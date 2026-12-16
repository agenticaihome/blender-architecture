"""Window generator (README section 11).

The hole itself is cut by :mod:`blender.geometry.wall`; this module only fills
it with a frame and a glass pane. Both are built in the wall's LOCAL frame and
then transformed, so the window is positioned from the wall's current length -
resize the wall and the window slides with it.
"""

from __future__ import annotations

from typing import List, Optional

import bpy
from mathutils import Vector

from ..materials import palette, wood
from . import common

FRAME_W = 0.08   # how far the frame reaches into the opening
FRAME_D = 0.06   # frame depth beyond the wall face
GLASS_T = 0.02


#: Glazing bars (a cross) of the divided panes, for every style but modern.
MUNTIN_W = 0.035
MUNTIN_D = 0.04


def build_window(
    wall,
    opening,
    coll: Optional["bpy.types.Collection"] = None,
    lintel: bool = False,
    muntins: bool = True,
    style: Optional[str] = None,
) -> List["bpy.types.Object"]:
    coll = coll or common.get_subcollection("Openings")
    matrix = common.wall_matrix(wall)
    centre = common.opening_local_centre(wall, opening)
    w = float(opening.width)
    h = float(opening.height)
    t = float(wall.thickness)

    objects: List["bpy.types.Object"] = []

    # --- frame: four bars around the opening ------------------------------
    bars = (
        # (name, size, local offset from the opening centre)
        ("bottom", (w, t + FRAME_D, FRAME_W), (0.0, 0.0, -h / 2.0 + FRAME_W / 2.0)),
        ("top", (w, t + FRAME_D, FRAME_W), (0.0, 0.0, h / 2.0 - FRAME_W / 2.0)),
        ("left", (FRAME_W, t + FRAME_D, h), (-w / 2.0 + FRAME_W / 2.0, 0.0, 0.0)),
        ("right", (FRAME_W, t + FRAME_D, h), (w / 2.0 - FRAME_W / 2.0, 0.0, 0.0)),
    )
    for label, size, offset in bars:
        obj = common.make_box(
            f"AIG_window_{wall.id}_{label}",
            size,
            Vector(centre) + Vector(offset),
            coll,
        )
        obj.matrix_world = matrix @ obj.matrix_world
        palette.assign(obj, "FRAME", style)
        common.shade_flat(obj)
        obj["aig_type"] = "window_frame"
        obj["aig_wall_id"] = wall.id
        objects.append(obj)

    # --- glass -------------------------------------------------------------
    glass = common.make_box(
        f"AIG_window_{wall.id}_glass",
        (w - 2 * FRAME_W, GLASS_T, h - 2 * FRAME_W),
        centre,
        coll,
    )
    glass.matrix_world = matrix @ glass.matrix_world
    palette.assign(glass, "GLASS")
    common.shade_flat(glass)
    glass["aig_type"] = "window_glass"
    glass["aig_wall_id"] = wall.id
    objects.append(glass)

    for obj in objects[:4]:
        vertical = obj.name.endswith(("_left", "_right"))
        wood.tag_pieces(obj.data, [len(obj.name) * 0.29] * len(obj.data.polygons),
                        [vertical] * len(obj.data.polygons))

    if muntins:
        inner_w, inner_h = w - 2 * FRAME_W, h - 2 * FRAME_W
        bm = common.box_bmesh((MUNTIN_W, MUNTIN_D, inner_h), centre)
        bars = bpy.data.meshes.new("_bars")
        common.box_bmesh((inner_w, MUNTIN_D, MUNTIN_W), centre).to_mesh(bars)
        bm.from_mesh(bars)
        bpy.data.meshes.remove(bars)
        cross = common.new_mesh_object(f"AIG_window_{wall.id}_muntins", bm, coll)
        cross.matrix_world = matrix @ cross.matrix_world
        palette.assign(cross, "FRAME", style)
        common.shade_flat(cross)
        wood.tag_pieces(cross.data, [0.5] * len(cross.data.polygons),
                        [i < 6 for i in range(len(cross.data.polygons))])
        cross["aig_type"] = "window_muntin"
        cross["aig_wall_id"] = wall.id
        objects.append(cross)

    piece = common.sill(wall, opening, coll, f"AIG_window_{wall.id}_sill")
    if piece is not None:
        objects.append(piece)
    if lintel:
        piece = common.lintel(wall, opening, coll, f"AIG_window_{wall.id}_lintel")
        if piece is not None:
            objects.append(piece)
    return objects
