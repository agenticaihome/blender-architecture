"""Door generator (README section 11).

Like :mod:`blender.geometry.window`, the hole is already cut by the wall
generator. Here we add a jamb (three sides - no sill, doors meet the floor)
and the leaf itself, slightly inset so it reads as a door and not a plug.

The leaf is made of vertical planks (README section 13, wood: "piezas
ligeramente diferentes"): one mesh, each plank a little thicker or thinner,
shorter or longer than its neighbours, with soft edges and its own shade and
grain (``aig_piece``). The randomness comes from the wall id, so it is the
same in every regeneration.
"""

from __future__ import annotations

import random
from typing import List, Optional

import bmesh
import bpy
from mathutils import Vector

from ..materials import palette, wood
from . import common

JAMB_W = 0.09
JAMB_D = 0.06
LEAF_T = 0.06


def build_door(
    wall,
    opening,
    coll: Optional["bpy.types.Collection"] = None,
    lintel: bool = False,
    style: Optional[str] = None,
) -> List["bpy.types.Object"]:
    coll = coll or common.get_subcollection("Openings")
    matrix = common.wall_matrix(wall)
    centre = common.opening_local_centre(wall, opening)
    w = float(opening.width)
    h = float(opening.height)
    t = float(wall.thickness)

    objects: List["bpy.types.Object"] = []

    jambs = (
        ("top", (w, t + JAMB_D, JAMB_W), (0.0, 0.0, h / 2.0 - JAMB_W / 2.0)),
        ("left", (JAMB_W, t + JAMB_D, h), (-w / 2.0 + JAMB_W / 2.0, 0.0, 0.0)),
        ("right", (JAMB_W, t + JAMB_D, h), (w / 2.0 - JAMB_W / 2.0, 0.0, 0.0)),
    )
    for label, size, offset in jambs:
        obj = common.make_box(
            f"AIG_door_{wall.id}_{label}",
            size,
            Vector(centre) + Vector(offset),
            coll,
        )
        obj.matrix_world = matrix @ obj.matrix_world
        palette.assign(obj, "FRAME", style)
        common.shade_flat(obj)
        obj["aig_type"] = "door_frame"
        obj["aig_wall_id"] = wall.id
        objects.append(obj)

    leaf = build_leaf(
        f"AIG_door_{wall.id}_leaf",
        (w - 2 * JAMB_W, LEAF_T, h - JAMB_W),
        Vector(centre) + Vector((0.0, 0.0, -JAMB_W / 2.0)),
        coll,
        seed=wall.id,
    )
    leaf.matrix_world = matrix @ leaf.matrix_world
    palette.assign(leaf, "WOOD", style)
    leaf["aig_type"] = "door_leaf"
    leaf["aig_wall_id"] = wall.id
    objects.append(leaf)

    for obj in objects[:3]:
        # jambs: the grain follows each piece (vertical posts, horizontal head)
        vertical = obj.name.endswith(("_left", "_right"))
        wood.tag_pieces(obj.data, [len(obj.name) * 0.137] * len(obj.data.polygons),
                        [vertical] * len(obj.data.polygons))

    if lintel:
        beam = common.lintel(wall, opening, coll, f"AIG_door_{wall.id}_lintel")
        if beam is not None:
            objects.append(beam)
    return objects


#: Planks of a door leaf: target width, gap between planks, bevel of the edges.
PLANK_W = 0.15
PLANK_GAP = 0.006
PLANK_BEVEL = 0.006


def build_leaf(name, size, centre, coll, seed="door") -> "bpy.types.Object":
    """The leaf as vertical planks in one mesh (local frame of the wall)."""
    width, thick, height = (float(v) for v in size)
    rng = random.Random(seed)
    count = max(2, round(width / PLANK_W))
    pitch = width / count
    bm = bmesh.new()
    for index in range(count):
        t = thick * rng.uniform(0.85, 1.1)
        h = height - rng.uniform(0.0, 0.012)
        verts = bmesh.ops.create_cube(bm, size=1.0)["verts"]
        bmesh.ops.scale(bm, vec=Vector((pitch - PLANK_GAP, t, h)), verts=verts)
        bmesh.ops.translate(
            bm,
            vec=Vector((-width / 2.0 + (index + 0.5) * pitch, rng.uniform(-0.004, 0.004),
                        (h - height) / 2.0)),
            verts=verts,
        )
    bmesh.ops.bevel(bm, geom=list(bm.edges), offset=PLANK_BEVEL, segments=1, affect="EDGES",
                    profile=0.5)
    pieces = []
    for face in bm.faces:
        index = min(count - 1, max(0, int((face.calc_center_median().x + width / 2.0) / pitch)))
        pieces.append(index + hash_unit(seed, index))
    bmesh.ops.translate(bm, vec=Vector(centre), verts=bm.verts)
    obj = common.new_mesh_object(name, bm, coll)
    wood.tag_pieces(obj.data, pieces, [True] * len(pieces))
    common.shade_flat(obj)
    return obj


def hash_unit(seed, index) -> float:
    return random.Random(f"{seed}:{index}").random()
