"""Wall generator (README section 9).

One mesh per wall - never one object per stone. With ``stone_walls`` the stones
are a Geometry Nodes modifier *on that same mesh* (:mod:`blender.materials.stone`)
so the object count stays flat regardless of how detailed the wall is.

Openings: we build the wall as a solid box and subtract a cutter box per
opening with an EXACT boolean, then bake the modifier.
Why boolean rather than authoring the holed mesh directly with bmesh:

* the wall stays a single closed manifold, so the roof boolean and any later
  modifier keep working;
* it generalises for free to openings that are not axis aligned in the wall
  (arched tops, corner windows) which is where this is going in Milestone 2;
* cost is negligible at this scale (a wall has < 10 openings).

The cutters are built in the wall's local frame and are deliberately longer
than the wall is thick, so the cut is clean on both faces instead of leaving
coplanar geometry.
"""

from __future__ import annotations

import zlib
from typing import List, Optional, Sequence, Tuple

import bmesh
import bpy
from mathutils import Vector

from ..materials import palette, stone as stone_mod
from . import common

#: Extra depth added to each side of an opening cutter.
CUT_BLEED = 0.05


def _cutter(wall, opening, coll: "bpy.types.Collection") -> "bpy.types.Object":
    centre = common.opening_local_centre(wall, opening)
    size = (
        float(opening.width),
        float(wall.thickness) + 2 * CUT_BLEED,
        float(opening.height),
    )
    obj = common.make_box(f"AIG_cut_{wall.id}_{opening.kind}", size, centre, coll)
    obj.matrix_world = common.wall_matrix(wall) @ obj.matrix_world
    return obj


def build_wall(
    wall,
    openings: Sequence = (),
    coll: Optional["bpy.types.Collection"] = None,
    staging: Optional["bpy.types.Collection"] = None,
    material: str = "STONE",
    stone: bool = False,
    style: Optional[str] = None,
    outward: Tuple[float, float, float] = (0.0, -1.0, 0.0),
) -> "bpy.types.Object":
    """Create one wall object, with its openings already cut out.

    ``stone`` puts real stones on the ``outward`` face (local axis) of an
    exterior wall; the wall itself becomes the mortar of the joints. Interior
    walls keep ``material``.
    """
    coll = coll or common.get_subcollection("Walls")
    staging = staging or common.get_subcollection("Staging")

    obj = common.make_box(
        f"AIG_wall_{wall.id}",
        (wall.length, float(wall.thickness), float(wall.height)),
        (0.0, 0.0, float(wall.height) / 2.0),
        coll,
    )
    obj.matrix_world = common.wall_matrix(wall)

    cutters: List["bpy.types.Object"] = [_cutter(wall, op, staging) for op in openings]
    if cutters:
        common.boolean_difference(obj, cutters)
        for cutter in cutters:
            mesh = cutter.data
            bpy.data.objects.remove(cutter, do_unlink=True)
            if mesh.users == 0:
                bpy.data.meshes.remove(mesh)

    stones = bool(stone) and wall.exterior
    palette.assign(obj, "MORTAR" if stones else material, style)
    common.shade_flat(obj)

    obj["aig_type"] = "wall"
    obj["aig_wall_id"] = wall.id
    obj["aig_exterior"] = wall.exterior
    obj["aig_length"] = wall.length

    if stones:
        stone_mod.add_stone_wall(
            obj, palette.get_or_create("STONE_BLOCK", style), outward=outward,
            seed=stable_seed(wall.id),
        )
    return obj


def stable_seed(text: str) -> int:
    """A seed from a name that is the same in every run (``hash()`` is salted per process)."""
    return zlib.crc32(text.encode("utf-8")) % 100003


def build_walls(
    floor,
    base_z: float = 0.0,
    coll: Optional["bpy.types.Collection"] = None,
    material: str = "STONE",
    stone: bool = False,
    style: Optional[str] = None,
) -> List["bpy.types.Object"]:
    coll = coll or common.get_subcollection("Walls")
    objects = []
    for wall in floor.walls(base_z=base_z):
        objects.append(
            build_wall(
                wall,
                openings=floor.openings_for(wall.id),
                coll=coll,
                material=material,
                stone=stone,
                style=style,
                outward=common.outward_axis(wall, floor),
            )
        )
    return objects
