"""Prototypes of the vegetation and props (README section 15): built in code, never loaded.

Trees (two round ones and a pine), a bush, two rocks, a path stone, a mushroom,
two grass tufts and a flower: small meshes with soft, rounded shapes. They live
in the ``AIG_Assets`` collection, which is not linked to the scene (they never
render by themselves); Geometry Nodes instance them (:mod:`.vegetation`). They
are rebuilt with the house, like everything else.

Face attributes for the shaders: ``aig_blob`` (which blob of a canopy) and
``aig_head`` (1 on a flower head or a mushroom cap).
"""

from __future__ import annotations

import math
import random
from typing import Dict, List, Sequence, Tuple

import bmesh
import bpy
from mathutils import Matrix, Vector, noise

from ..geometry import common
from ..materials import palette
from .layout import KINDS

#: Collections of prototypes; the prefix of the object names keeps the order of
#: the Geometry Nodes "Pick Instance" (Collection Info sorts by name).
PROPS = "AIG_Props"
TUFTS = "AIG_Tufts"
FLOWERS = "AIG_Flowers"


# ---------------------------------------------------------------------------
# bmesh pieces
# ---------------------------------------------------------------------------


def _blob(bm, centre, radius, scale=(1.0, 1.0, 1.0), lumps=0.12, subdiv=2, seed=0.0):
    """A lumpy sphere: an icosphere pushed in and out by noise. Returns its faces."""
    before = set(bm.faces)
    verts = bmesh.ops.create_icosphere(bm, subdivisions=subdiv, radius=radius)["verts"]
    for v in verts:
        offset = noise.noise(v.co * (2.2 / max(radius, 0.05)) + Vector((seed, seed * 0.7, 3.1)))
        v.co = v.co * (1.0 + lumps * offset)
        v.co = Vector((v.co.x * scale[0], v.co.y * scale[1], v.co.z * scale[2])) + Vector(centre)
    return [f for f in bm.faces if f not in before]


def _cone(bm, base_z, height, r_base, r_top, segments=8, centre=(0.0, 0.0), cap=True):
    before = set(bm.faces)
    verts = bmesh.ops.create_cone(bm, cap_ends=cap, cap_tris=False, segments=segments,
                                  radius1=r_base, radius2=r_top, depth=height)["verts"]
    bmesh.ops.translate(bm, vec=Vector((centre[0], centre[1], base_z + height / 2.0)), verts=verts)
    return [f for f in bm.faces if f not in before]


def _object(name, bm, coll, materials: Sequence[str], smooth=True, attributes=None):
    """Make the object; ``attributes`` maps a face attribute name to one value per face."""
    # bmesh -> mesh clamps the material indices to the slots the mesh has (none yet)
    indices = [f.material_index for f in bm.faces]
    obj = common.new_mesh_object(name, bm, coll)
    obj.data.materials.clear()
    for key in materials:
        obj.data.materials.append(palette.get_or_create(key))
    obj.data.polygons.foreach_set("material_index", indices)
    for poly in obj.data.polygons:
        poly.use_smooth = smooth
    for attr_name, values in (attributes or {}).items():
        attr = obj.data.attributes.new(attr_name, "FLOAT", "FACE")
        attr.data.foreach_set("value", [float(v) for v in values])
    return obj


class _Faces:
    """Collects material index and attribute values per face while building a bmesh."""

    def __init__(self, bm):
        self.bm = bm
        self.material: Dict = {}
        self.values: Dict[str, Dict] = {}

    def tag(self, faces, material=0, **attrs):
        for face in faces:
            face.material_index = material
            self.material[face] = material
            for name, value in attrs.items():
                self.values.setdefault(name, {})[face] = value

    def attributes(self):
        faces = list(self.bm.faces)
        return {name: [table.get(f, 0.0) for f in faces] for name, table in self.values.items()}


# ---------------------------------------------------------------------------
# prototypes
# ---------------------------------------------------------------------------


def _tree_round(coll, name, blobs: List[Tuple], trunk_h, seed):
    bm = bmesh.new()
    faces = _Faces(bm)
    faces.tag(_cone(bm, -0.2, trunk_h + 0.2, 0.17, 0.11, 8), 0)
    for index, (centre, radius) in enumerate(blobs):
        faces.tag(_blob(bm, centre, radius, lumps=0.14, seed=seed + index), 1,
                  aig_blob=index / max(1, len(blobs) - 1))
    attrs = faces.attributes()
    return _object(name, bm, coll, ("BARK", "FOLIAGE"), attributes=attrs)


def _tree_pine(coll, name):
    bm = bmesh.new()
    faces = _Faces(bm)
    faces.tag(_cone(bm, -0.2, 1.2, 0.15, 0.1, 8), 0)
    tiers = ((0.8, 1.6, 1.3), (1.6, 1.35, 1.05), (2.35, 1.15, 0.8), (3.0, 1.0, 0.5))
    for index, (z, h, r) in enumerate(tiers):
        tier = _cone(bm, z, h, r, 0.06, 12)
        # soften: bulge the lower ring outwards a little
        for f in tier:
            for v in f.verts:
                if v.co.z < z + 0.05:
                    v.co.z -= 0.08
        faces.tag(tier, 1, aig_blob=index / 3.0)
    attrs = faces.attributes()
    return _object(name, bm, coll, ("BARK", "FOLIAGE"), attributes=attrs)


def _bush(coll, name):
    bm = bmesh.new()
    faces = _Faces(bm)
    for index, (centre, radius) in enumerate((((0.0, 0.0, 0.38), 0.5), ((0.38, 0.12, 0.3), 0.38),
                                               ((-0.32, -0.1, 0.3), 0.4), ((0.05, -0.3, 0.32), 0.34))):
        faces.tag(_blob(bm, centre, radius, scale=(1.0, 1.0, 0.85), lumps=0.16, seed=40 + index), 0,
                  aig_blob=index / 3.0)
    return _object(name, bm, coll, ("FOLIAGE",), attributes=faces.attributes())


def _rock(coll, name, scale, subdiv, seed):
    bm = bmesh.new()
    _blob(bm, (0.0, 0.0, 0.12), 0.5, scale=scale, lumps=0.28, subdiv=subdiv, seed=seed)
    return _object(name, bm, coll, ("ROCK",), smooth=subdiv > 1)


def _path_stone(coll, name):
    bm = bmesh.new()
    verts = bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=10, radius1=0.22,
                                  radius2=0.2, depth=0.08)["verts"]
    for v in verts:
        wobble = 1.0 + 0.18 * noise.noise(Vector((v.co.x * 6.0, v.co.y * 6.0, 1.7)))
        v.co.x *= wobble * 1.15
        v.co.y *= wobble * 0.9
        v.co.z += 0.015
    bmesh.ops.bevel(bm, geom=list(bm.edges), offset=0.02, segments=1, affect="EDGES", profile=0.5)
    return _object(name, bm, coll, ("ROCK",))


def _mushroom(coll, name):
    bm = bmesh.new()
    faces = _Faces(bm)
    faces.tag(_cone(bm, -0.02, 0.14, 0.03, 0.025, 8), 0, aig_head=0.0)
    cap = _blob(bm, (0.0, 0.0, 0.12), 0.075, scale=(1.0, 1.0, 0.55), lumps=0.05, subdiv=2, seed=7)
    faces.tag(cap, 0, aig_head=1.0)
    return _object(name, bm, coll, ("MUSHROOM",), attributes=faces.attributes())


def _tuft(coll, name, blades, seed):
    """Grass blades of unit height (instances scale them to 15-35 cm)."""
    rng = random.Random(seed)
    bm = bmesh.new()
    for _ in range(blades):
        a = rng.uniform(0, 2 * math.pi)
        r = rng.uniform(0.0, 0.18)
        x, y = math.cos(a) * r, math.sin(a) * r
        h = rng.uniform(0.6, 1.0)
        lean = rng.uniform(0.1, 0.35)
        turn = rng.uniform(0, 2 * math.pi)
        dx, dy = math.cos(turn), math.sin(turn)
        w = rng.uniform(0.035, 0.05)
        px, py = -dy * w, dx * w
        pts = [(x - px, y - py, 0.0), (x + px, y + py, 0.0),
               (x + px * 0.6 + dx * lean * 0.35, y + py * 0.6 + dy * lean * 0.35, h * 0.55),
               (x - px * 0.6 + dx * lean * 0.35, y - py * 0.6 + dy * lean * 0.35, h * 0.55),
               (x + dx * lean, y + dy * lean, h)]
        v = [bm.verts.new(p) for p in pts]
        bm.faces.new((v[0], v[1], v[2], v[3]))
        bm.faces.new((v[3], v[2], v[4]))
    return _object(name, bm, coll, ("BLADE",))


def _flower(coll, name, seed):
    rng = random.Random(seed)
    bm = bmesh.new()
    faces = _Faces(bm)
    lean = rng.uniform(-0.15, 0.15)
    stem = [bm.verts.new(p) for p in ((-0.012, 0, 0), (0.012, 0, 0), (0.008 + lean, 0, 1.0),
                                       (-0.008 + lean, 0, 1.0))]
    faces.tag([bm.faces.new(stem)], 0, aig_head=0.0)
    faces.tag(_blob(bm, (lean, 0.0, 1.0), 0.09, scale=(1.0, 1.0, 0.6), lumps=0.2, subdiv=1,
                    seed=seed), 0, aig_head=1.0)
    return _object(name, bm, coll, ("FLOWER",), attributes=faces.attributes())


# ---------------------------------------------------------------------------
# the collections
# ---------------------------------------------------------------------------


def _collection(name: str, parent) -> "bpy.types.Collection":
    coll = bpy.data.collections.new(name)
    parent.children.link(coll)
    return coll


def build_assets() -> Dict[str, "bpy.types.Collection"]:
    """(Re)build every prototype; returns the collections by role."""
    remove_assets()
    root = bpy.data.collections.new(common.ASSETS_COLLECTION)
    props = _collection(PROPS, root)
    builders = {
        "tree_round": lambda n: _tree_round(props, n, (((0.0, 0.0, 2.35), 1.05),
                                                     ((0.6, 0.25, 2.0), 0.75),
                                                     ((-0.55, -0.2, 2.05), 0.8),
                                                     ((0.15, -0.5, 2.8), 0.72),
                                                     ((-0.2, 0.45, 2.85), 0.75)), 1.7, 1.0),
        "tree_round_b": lambda n: _tree_round(props, n, (((0.0, 0.0, 2.6), 0.85),
                                                       ((0.0, 0.05, 3.35), 0.72),
                                                       ((0.38, 0.1, 2.95), 0.62),
                                                       ((-0.35, -0.2, 2.95), 0.62)), 2.1, 9.0),
        "tree_pine": lambda n: _tree_pine(props, n),
        "bush": lambda n: _bush(props, n),
        "rock": lambda n: _rock(props, n, (1.25, 0.95, 0.65), 2, 3.0),
        "rock_b": lambda n: _rock(props, n, (0.9, 1.15, 0.8), 1, 11.0),
        "path_stone": lambda n: _path_stone(props, n),
        "mushroom": lambda n: _mushroom(props, n),
    }
    for index, kind in enumerate(KINDS):
        builders[kind](f"AIG_asset_{index}_{kind}")
    tufts = _collection(TUFTS, root)
    _tuft(tufts, "AIG_asset_tuft_0", 11, 1)
    _tuft(tufts, "AIG_asset_tuft_1", 8, 2)
    flowers = _collection(FLOWERS, root)
    _flower(flowers, "AIG_asset_flower_0", 3)
    _flower(flowers, "AIG_asset_flower_1", 4)
    return {"props": props, "tufts": tufts, "flowers": flowers}


def remove_assets() -> None:
    root = bpy.data.collections.get(common.ASSETS_COLLECTION)
    if root is not None:
        common.purge_collection(root)
