"""A site of many houses (README section 24, Fase 15 - Rendimiento): a village to measure and to
render, without changing the house model.

The model is one house (``House``). A site is a list of placements ``(house, x, y, rotation)``
plus trees and decorative elements around them; it is built here, in Blender only, with the
principles of README section 24:

* **Caching of unchanged house geometry**: every distinct house (by its canonical JSON) is
  generated ONCE (``generator.generate_house``) into a collection of its own, kept out of the
  scene; every placement is an **instance** of that collection (an empty with
  ``instance_type = 'COLLECTION'``). 100 copies of 6 houses cost 6 generations, and the meshes
  exist once in memory (Cycles instances them in its BVH).
* **LOD / hide far detail**: placements farther than ``lod`` metres from the camera instance a
  *proxy* of their house instead: its floors as plain prisms and its roof as plain faces (no
  openings, stones, tiles, furniture or stairs), a few dozen faces.
* **Geometry Nodes instancing** for the trees (``trees``) and the decorative elements
  (``decor``: rocks, bushes, path stones, mushrooms): one points object each, the prototypes
  of blender/environment/assets.py instanced on them (never realized).
* ``mode="naive"`` (for the "before" numbers) generates every placement on its own (no cache,
  no proxy) and realizes the trees and stones (real geometry, like the garden props of a house):
  what N calls of ``generate_house`` and a realized scatter cost.

Where things go (``placements``, ``scatter``, ``lod_split``, ``key``) is pure Python:
blender/model/site.py (tests/test_site.py).
"""

from __future__ import annotations

import math
from typing import Dict, Sequence, Tuple

import bmesh
import bpy
from mathutils import Matrix

from ..model.site import Placement, key, lod_split, placements, scatter  # noqa: F401

SITE_COLLECTION = "AIG_Site"
SOURCES_COLLECTION = "AIG_SiteSources"

# ---------------------------------------------------------------------------------------------
# Blender
# ---------------------------------------------------------------------------------------------


def _rename_tree(coll, prefix: str) -> None:
    """Give a generated house collection (and its children) names of their own, so that the
    next ``generate_house`` makes new ``AIG_House`` / ``AIG_Walls``... collections."""
    for child in list(coll.children):
        _rename_tree(child, prefix)
    coll.name = prefix + coll.name


def _sources() -> "bpy.types.Collection":
    """The collection of the cached houses and proxies: in bpy.data, not in the scene (the
    instances draw them)."""
    coll = bpy.data.collections.get(SOURCES_COLLECTION)
    if coll is None:
        coll = bpy.data.collections.new(SOURCES_COLLECTION)
    return coll


def _site(scene) -> "bpy.types.Collection":
    coll = bpy.data.collections.get(SITE_COLLECTION)
    if coll is None:
        coll = bpy.data.collections.new(SITE_COLLECTION)
    if coll.name not in {c.name for c in scene.collection.children}:
        scene.collection.children.link(coll)
    return coll


def generate_cached(house, name: str, scene) -> "bpy.types.Collection":
    """Generate ``house`` (no environment) and keep it as the collection ``name`` out of the
    scene."""
    from . import common, generator

    generator.generate_house(house, scene=scene, environment=False, validate=False)
    coll = bpy.data.collections[common.HOUSE_COLLECTION]
    scene.collection.children.unlink(coll)
    _rename_tree(coll, name + "_")
    _sources().children.link(coll)
    _centre(coll, house)
    return coll


def _centre(coll, house) -> None:
    """Instances of ``coll`` are centred on the middle of the house (its placement point)."""
    x0, y0, x1, y1 = house.footprint()
    coll.instance_offset = ((x0 + x1) / 2.0, (y0 + y1) / 2.0, 0.0)


def generate_proxy(house, name: str) -> "bpy.types.Collection":
    """A light stand-in of ``house`` for far placements: every floor a prism over the outline of
    its rooms, the roof as its plain faces; the house's wall and roof materials."""
    from ..materials import palette
    from ..model import geom2d, roofs
    from . import common, generator

    coll = bpy.data.collections.new(name)
    _sources().children.link(coll)
    wall = palette.get_or_create("STONE" if house.style in generator.STONE_STYLES else "PLASTER", house.style)
    bm = bmesh.new()
    for f in house.floors:
        z0 = house.base_z(f.level)
        for loop in geom2d.outline([r.points for r in f.rooms]):
            if geom2d.area(loop) <= 0:
                continue
            part = common.polygon_prism_bmesh(geom2d.simplify(loop), z0, z0 + float(f.height))
            mesh = bpy.data.meshes.new("tmp")
            part.to_mesh(mesh)
            part.free()
            bm.from_mesh(mesh)
            bpy.data.meshes.remove(mesh)
    walls = common.new_mesh_object(name + "_walls", bm, coll)
    walls.data.materials.append(wall)
    roof_mat = palette.get_or_create("ROOF", house.style)
    geo = roofs.geometry(house)
    bm = bmesh.new()
    for face in geo.faces:
        verts = [bm.verts.new(p) for p in face.points]
        if len(verts) >= 3:
            try:
                bm.faces.new(verts)
            except ValueError:
                pass
    roof = common.new_mesh_object(name + "_roof", bm, coll)
    roof.data.materials.append(roof_mat)
    for obj in (walls, roof):
        obj["aig_type"] = "proxy"
    _centre(coll, house)
    return coll


def _instance(name: str, source, x: float, y: float, rotation: float, coll) -> "bpy.types.Object":
    empty = bpy.data.objects.new(name, None)
    empty.instance_type = "COLLECTION"
    empty.instance_collection = source
    empty.matrix_world = Matrix.Translation((x, y, 0.0)) @ Matrix.Rotation(math.radians(rotation), 4, "Z")
    coll.objects.link(empty)
    return empty


def clear_site() -> None:
    from . import common

    for name in (SITE_COLLECTION, SOURCES_COLLECTION, common.ASSETS_COLLECTION + "_site"):
        coll = bpy.data.collections.get(name)
        if coll is not None:
            common.purge_collection(coll)


def build_site(places: Sequence[Placement], trees: int = 0, decor: int = 0, mode: str = "lod",
               camera: Tuple[float, float, float] = (0.0, 0.0, 0.0), lod: float = 70.0,
               seed: int = 0, scene=None) -> Dict:
    """Build the site; return what it made (counts, unique houses, proxies, the scatter)."""
    from ..environment import assets, vegetation
    from . import common

    scene = scene or bpy.context.scene
    clear_site()
    site = _site(scene)
    stats = {"mode": mode, "placements": len(places), "generated": 0, "proxies": 0, "full": 0,
             "trees": 0, "decor": 0}
    cache: Dict[str, object] = {}
    proxies: Dict[str, object] = {}
    near = lod_split(places, camera, lod) if mode == "lod" else [True] * len(places)
    for i, ((house, x, y, rot), full) in enumerate(zip(places, near)):
        k = key(house) if mode != "naive" else "%s_%d" % (key(house), i)
        if full:
            if k not in cache:
                cache[k] = generate_cached(house, "AIG_SiteHouse_%d" % len(cache), scene)
                stats["generated"] += 1
            source = cache[k]
            stats["full"] += 1
        else:
            if k not in proxies:
                proxies[k] = generate_proxy(house, "AIG_SiteProxy_%d" % len(proxies))
            source = proxies[k]
            stats["proxies"] += 1
        _instance("AIG_site_%d" % i, source, x, y, rot, site)
    # the prototypes after the houses (generate_house clears AIG_Assets)
    if trees or decor:
        protos = assets.build_assets()["props"]
        root = bpy.data.collections.get(common.ASSETS_COLLECTION)
        root.name = common.ASSETS_COLLECTION + "_site"  # the next generate_house keeps it
        if trees:
            pts = scatter(trees, ("tree_round", "tree_round_b", "tree_pine"), places, 3.0, seed)
            obj = vegetation._points("AIG_site_trees", pts, protos, site, realize=mode == "naive")
            stats["trees"] = len(pts)
            obj["aig_type"] = "site_trees"
        if decor:
            pts = scatter(decor, ("rock", "rock_b", "bush", "path_stone", "mushroom"), places, 1.5, seed + 1)
            obj = vegetation._points("AIG_site_decor", pts, protos, site, realize=mode == "naive")
            stats["decor"] = len(pts)
            obj["aig_type"] = "site_decor"
    return stats
