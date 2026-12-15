"""Roof generator - gable only (README section 12, V1).

Two slabs meeting at a ridge, plus a triangular gable wall at each end so the
loft is closed. The roof is anchored at the top of the walls: the ridge rises
``(span/2) * tan(pitch)`` above the wall plate and the overhang continues the
same slope outwards, hanging ``overhang * tan(pitch)`` below it.

Milestone 2 (README section 13, "Tejados"): each slab is the wooden deck (its
underside is the soffit seen under the eaves) and carries the tiles, laid by
the ``AIG_RoofTiles`` Geometry Nodes modifier (:mod:`blender.materials.roof`).
A rounded ridge cap closes the top. The gables are plaster with a timber frame
(beams) in the cottage and medieval styles.
"""

from __future__ import annotations

import math
from typing import List, Optional

import bmesh
import bpy
from mathutils import Euler, Matrix, Vector

from ..materials import palette, roof as roof_mat, wood
from . import common

#: Styles with a timber-framed (half-timbered) gable.
TIMBER_STYLES = ("cottage", "medieval", "fantasy")
BEAM_W = 0.16      # width of a gable beam
BEAM_PROUD = 0.035 # how far the beams stand out of the gable face
RIDGE_R = 0.15     # radius of the ridge cap


def build_roof(
    house,
    coll: Optional["bpy.types.Collection"] = None,
    tiles: bool = True,
) -> List["bpy.types.Object"]:
    coll = coll or common.get_subcollection("Roof")
    style = getattr(house, "style", None)
    roof = house.roof
    from ..model import roofs as roofs_mod  # pure Python: the roof of any plan

    geo = roofs_mod.geometry(house)
    if not geo.legacy:  # hip, flat, or a gable roof over a plan that is not one rectangle
        return _build_faces(house, geo, coll, tiles, style)
    x0, y0, x1, y1 = house.footprint()
    width = x1 - x0
    depth = y1 - y0
    axis = roof.resolved_ridge_axis(width, depth)

    eave_z = house.total_height          # top of the walls
    ridge_z = eave_z + roof.height_for(width, depth)
    run = roof.slope_run(width, depth)   # ridge -> overhang edge, horizontal
    drop = roof.eave_drop()              # how far below eave_z the edge sits
    thickness = float(roof.thickness)
    overhang = float(roof.overhang)

    cx = (x0 + x1) / 2.0
    cy = (y0 + y1) / 2.0
    # length of the ridge itself, extended by the overhang at the gable ends
    ridge_len = (width if axis == "x" else depth) + 2 * overhang

    objects: List["bpy.types.Object"] = []

    # -- the two sloped slabs ----------------------------------------------
    # Built from explicit world-space corners rather than a rotated box: the
    # Euler signs for "tilt away from the ridge" flip with the ridge axis and
    # are easy to get backwards (a V instead of a roof). Naming the four
    # corners makes the shape self-evident and matches what the tests assert.
    angle = math.radians(float(roof.pitch))
    # NOTE: distinct from `eave_z` (the wall top). This is the outer edge of
    # the overhang, which hangs `overhang * tan(pitch)` BELOW the wall top.
    # Reusing the name here silently dropped the gable triangles by that much.
    overhang_z = ridge_z - run * math.tan(angle)
    half_ridge = ridge_len / 2.0

    for side in (-1, 1):
        if axis == "x":
            # ridge runs along X; the slab falls away along Y
            top = [
                Vector((cx - half_ridge, cy, ridge_z)),
                Vector((cx + half_ridge, cy, ridge_z)),
                Vector((cx + half_ridge, cy + side * run, overhang_z)),
                Vector((cx - half_ridge, cy + side * run, overhang_z)),
            ]
        else:
            # ridge runs along Y; the slab falls away along X
            top = [
                Vector((cx, cy - half_ridge, ridge_z)),
                Vector((cx, cy + half_ridge, ridge_z)),
                Vector((cx + side * run, cy + half_ridge, overhang_z)),
                Vector((cx + side * run, cy - half_ridge, overhang_z)),
            ]

        bm = bmesh.new()
        verts = [bm.verts.new(p) for p in top]
        face = bm.faces.new(verts)
        bm.normal_update()
        # Thicken downwards along the face normal so the slab has a soffit.
        normal = face.normal.copy()
        if normal.z < 0:
            bmesh.ops.reverse_faces(bm, faces=[face])
            bm.normal_update()
            normal = face.normal.copy()
        # Extrude UPWARD: the rafter plane becomes the slab's underside and the
        # tiles sit on top of it, like real construction. Extruding downward
        # instead would make the slab's TOP face coplanar with the gable
        # triangle's sloped edge, which z-fights into a white line at the eave.
        result = bmesh.ops.extrude_face_region(bm, geom=[face])
        moved = [v for v in result["geom"] if isinstance(v, bmesh.types.BMVert)]
        bmesh.ops.translate(bm, vec=normal * thickness, verts=moved)
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)

        obj = common.new_mesh_object(
            f"AIG_roof_slab_{'a' if side < 0 else 'b'}", bm, coll
        )
        palette.assign(obj, "WOOD")
        common.shade_flat(obj)
        obj["aig_type"] = "roof_slab"
        obj["aig_slab_side"] = side
        if tiles:
            _tile(obj, top, normal, thickness, roof.material, style, side)
        objects.append(obj)

    # -- gable end walls ----------------------------------------------------
    # Triangle profile in the plane perpendicular to the ridge, from the wall
    # top up to the ridge. Built as a prism so it has thickness.
    half_span = (depth if axis == "x" else width) / 2.0
    profile = [
        (-half_span, eave_z),
        (half_span, eave_z),
        (0.0, ridge_z),
    ]
    top_floor = max(house.floors, key=lambda f: f.level)
    gable_t = float(top_floor.wall_thickness)
    timber = style in TIMBER_STYLES
    for side in (-1, 1):
        bm = common.prism_bmesh(profile, gable_t)
        if timber:
            _timber_frame(bm, side * gable_t / 2.0, side, half_span, eave_z, ridge_z)
        obj = common.new_mesh_object(
            f"AIG_roof_gable_{'a' if side < 0 else 'b'}", bm, coll
        )
        # prism_bmesh builds in (x=thickness, y=span, z=height) - place it at
        # the correct end of the ridge, on the line of the end wall (like the
        # wall boxes, centred on it), and rotate if the ridge runs along Y.
        if axis == "x":
            loc = Vector((cx + side * (width / 2.0), cy, 0.0))
            obj.matrix_world = Matrix.Translation(loc)
        else:
            loc = Vector((cx, cy + side * (depth / 2.0), 0.0))
            obj.matrix_world = Matrix.Translation(loc) @ Euler(
                (0.0, 0.0, math.radians(90.0)), "XYZ"
            ).to_matrix().to_4x4()
        palette.assign(obj, "PLASTER")
        if timber:
            obj.data.materials.append(palette.get_or_create("BEAM"))
            for poly in obj.data.polygons:
                poly.material_index = 1 if poly.index >= 5 else 0
            wood.tag_pieces(obj.data, [0.0] * 5 + [(i // 6) * 0.618 % 1.0 + i // 6
                                                   for i in range(len(obj.data.polygons) - 5)])
        common.shade_flat(obj)
        obj["aig_type"] = "roof_gable"
        objects.append(obj)

    if tiles:
        objects.append(_ridge_cap(cx, cy, axis, ridge_len, ridge_z, thickness, angle, roof, style,
                                  coll))

    for obj in objects:
        obj["aig_ridge_z"] = ridge_z
        obj["aig_eave_z"] = eave_z
    return objects


def _tile(slab, top, normal, thickness, material, style, side) -> None:
    """Lay the tiles on the top face of ``slab`` (four corners ``top``: ridge, ridge, eave, eave)."""
    up = normal.normalized()
    origin, end = top[0] + up * thickness, top[1] + up * thickness
    down = (top[3] - top[0]).normalized()
    along = (top[1] - top[0]).normalized()
    if along.cross(down).dot(up) < 0:  # keep (along, down, up) right-handed
        origin, along = end, -along
    frame = Matrix((along, down, up)).transposed()
    roof_mat.add_tiles(
        slab, palette.get_or_create(material, style), origin=origin, along=along, down=down,
        up=up, rotation=frame.to_euler(), width=(top[1] - top[0]).length,
        slope=(top[3] - top[0]).length, seed=11 if side < 0 else 23,
    )


def _ridge_cap(cx, cy, axis, length, ridge_z, thickness, angle, roof, style, coll):
    """A rounded cap along the ridge, over the joint of the two rows of tiles."""
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=12, radius1=RIDGE_R,
                          radius2=RIDGE_R, depth=length + 0.04)
    # the cone is along Z: lay it along the ridge
    turn = Euler((0.0, math.radians(90.0), 0.0) if axis == "x" else (math.radians(90.0), 0.0, 0.0))
    bmesh.ops.rotate(bm, cent=Vector(), matrix=turn.to_matrix(), verts=bm.verts)
    top = ridge_z + thickness / max(0.2, math.cos(angle)) - 0.01
    bmesh.ops.translate(bm, vec=Vector((cx, cy, top)), verts=bm.verts)
    obj = common.new_mesh_object("AIG_roof_ridge", bm, coll)
    palette.assign(obj, "ROOF_RIDGE", style)
    for poly in obj.data.polygons:
        poly.use_smooth = True
    obj["aig_type"] = "roof_ridge"
    return obj


def _timber_frame(bm, face_x, side, half_span, eave_z, ridge_z) -> None:
    """Beams on the outer face of a gable (local frame of the prism: x = thickness).

    A sole beam on the wall plate, a king post, two queen posts and two braces,
    all inside the triangle. Added to ``bm`` after the 5 faces of the prism.
    """
    rise = ridge_z - eave_z
    x = face_x + side * BEAM_PROUD / 2.0
    depth = abs(BEAM_PROUD) + 0.02
    x -= side * 0.01  # sunk 1 cm into the plaster so there is no gap

    def beam(y0, z0, y1, z1, width=BEAM_W):
        dy, dz = y1 - y0, z1 - z0
        length = math.hypot(dy, dz)
        verts = bmesh.ops.create_cube(bm, size=1.0)["verts"]
        bmesh.ops.scale(bm, vec=Vector((depth, length, width)), verts=verts)
        rot = Euler((math.atan2(dz, dy), 0.0, 0.0)).to_matrix()
        bmesh.ops.rotate(bm, cent=Vector(), matrix=rot, verts=verts)
        bmesh.ops.translate(bm, vec=Vector((x, (y0 + y1) / 2.0, (z0 + z1) / 2.0)), verts=verts)

    def height_at(y):  # the sloped edge of the gable
        return eave_z + rise * (1.0 - abs(y) / half_span)

    inset = BEAM_W * 0.9
    beam(-half_span + 0.05, eave_z + BEAM_W / 2.0, half_span - 0.05, eave_z + BEAM_W / 2.0)
    beam(0.0, eave_z + BEAM_W, 0.0, ridge_z - inset * 1.6)
    queen = half_span * 0.5
    for sign in (-1.0, 1.0):
        y = sign * queen
        beam(y, eave_z + BEAM_W, y, height_at(y) - inset * 1.3)
        beam(sign * (queen - BEAM_W * 0.4), eave_z + BEAM_W * 1.1,
             sign * BEAM_W * 0.6, eave_z + rise * 0.55, BEAM_W * 0.8)


# ---------------------------------------------------------------------------
# any plan: the faces of blender/model/roofs.py (docs/FREE_FORM.md)
# ---------------------------------------------------------------------------


def _build_faces(house, geo, coll, tiles: bool, style) -> List["bpy.types.Object"]:
    """One slab per roof plane (the deck, tiles on it), a gable wall per gable face, a cap on
    every ridge, hip and valley; a flat roof is one slab. Same object kinds as the gable roof
    (``roof_slab`` / ``roof_gable`` / ``roof_ridge``), so the animation finds them."""
    roof = house.roof
    thickness = float(roof.thickness)
    objects: List["bpy.types.Object"] = []
    top_floor = max(house.floors, key=lambda f: f.level)
    gable_t = float(top_floor.wall_thickness)
    for k, face in enumerate(geo.faces):
        pts = [Vector(p) for p in face.points]
        if face.kind == "gable":
            nx, ny, _ = face.normal
            half = Vector((nx, ny, 0.0)) * (gable_t / 2.0)
            bm = bmesh.new()
            outer = [bm.verts.new(p + half) for p in pts]
            inner = [bm.verts.new(p - half) for p in pts]
            bm.faces.new(outer)
            bm.faces.new(list(reversed(inner)))
            for i in range(len(pts)):
                j = (i + 1) % len(pts)
                bm.faces.new((outer[i], inner[i], inner[j], outer[j]))
            bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
            obj = common.new_mesh_object("AIG_roof_gable_%d" % k, bm, coll)
            palette.assign(obj, "PLASTER", style)
            common.shade_flat(obj)
            obj["aig_type"] = "roof_gable"
            objects.append(obj)
            continue
        bm = bmesh.new()
        verts = [bm.verts.new(p) for p in pts]
        bface = bm.faces.new(verts)
        bm.normal_update()
        normal = bface.normal.copy()
        if normal.z < 0:
            bmesh.ops.reverse_faces(bm, faces=[bface])
            bm.normal_update()
            normal = bface.normal.copy()
        result = bmesh.ops.extrude_face_region(bm, geom=[bface])
        moved = [v for v in result["geom"] if isinstance(v, bmesh.types.BMVert)]
        bmesh.ops.translate(bm, vec=normal * thickness, verts=moved)
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        obj = common.new_mesh_object("AIG_roof_slab_%d" % k, bm, coll)
        palette.assign(obj, "WOOD" if face.kind == "slope" else "MORTAR", style)
        common.shade_flat(obj)
        obj["aig_type"] = "roof_slab"
        obj["aig_slab_side"] = k
        if tiles and face.kind == "slope":
            _tile_face(obj, pts, normal, thickness, roof.material, style, k)
        objects.append(obj)
    if tiles:
        for k, (a, b) in enumerate(geo.ridges):
            cap = _cap(Vector(a), Vector(b), thickness, roof, style, coll, k)
            if cap is not None:
                objects.append(cap)
    ridge_z = max([p[2] for f in geo.faces for p in f.points] or [geo.eave])
    for obj in objects:
        obj["aig_ridge_z"] = ridge_z
        obj["aig_eave_z"] = geo.eave
    return objects


def _tile_face(slab, pts, normal, thickness, material, style, k) -> None:
    """Tiles on one roof plane: rows along its eave (the first edge of the face), from the eave up;
    the rows cover the box of the face and the tiles off the slab are dropped (Clip)."""
    up = normal.normalized()
    along = (pts[1] - pts[0]).normalized()
    down = up.cross(along).normalized()
    if down.z > 0:
        down = -down
    if along.cross(down).dot(up) < 0:  # keep (along, down, up) right-handed
        along = -along
    us = [(p - pts[0]).dot(along) for p in pts]
    vs = [(p - pts[0]).dot(down) for p in pts]
    origin = pts[0] + along * min(us) + down * min(vs) + up * thickness
    frame = Matrix((along, down, up)).transposed()
    roof_mat.add_tiles(
        slab, palette.get_or_create(material, style), origin=origin, along=along, down=down,
        up=up, rotation=frame.to_euler(), width=max(us) - min(us), slope=max(vs) - min(vs),
        seed=11 + 12 * k, clip=True,
    )


def _cap(a, b, thickness, roof, style, coll, k):
    """A rounded cap along a ridge, hip or valley (from a to b, on top of the slabs)."""
    length = (b - a).length
    if length < 0.05:
        return None
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=12, radius1=RIDGE_R,
                          radius2=RIDGE_R, depth=length + 0.04)
    direction = (b - a).normalized()
    turn = Vector((0.0, 0.0, 1.0)).rotation_difference(direction).to_matrix()
    bmesh.ops.rotate(bm, cent=Vector(), matrix=turn, verts=bm.verts)
    angle = math.radians(float(roof.pitch))
    lift = thickness / max(0.2, math.cos(angle)) - 0.01
    bmesh.ops.translate(bm, vec=(a + b) / 2.0 + Vector((0.0, 0.0, lift)), verts=bm.verts)
    obj = common.new_mesh_object("AIG_roof_ridge_%d" % k, bm, coll)
    palette.assign(obj, "ROOF_RIDGE", style)
    for poly in obj.data.polygons:
        poly.use_smooth = True
    obj["aig_type"] = "roof_ridge"
    return obj
