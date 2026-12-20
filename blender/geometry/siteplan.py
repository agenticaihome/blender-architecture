"""A site of many buildings in Blender (docs/MULTI_BUILDING.md), with #30's instancing.

* Every **distinct** house (by :func:`blender.model.siteplan.key`, a hash of its JSON without the
  ground) is generated ONCE into a collection kept out of the scene; every building is a
  collection **instance** of it (an empty), placed and turned like the building. Identical
  buildings share one source; an edited building has a new key and is generated again.
* The cache lives in this module between calls (the live link of the editor calls
  :func:`generate_site` on every change): a change regenerates only the houses whose key is new;
  moving or turning a building only moves its instance; sources nobody uses are purged.
* One ground for the whole site (:class:`blender.environment.site_layout.SiteLayout`): the
  terrain with a flat pad under each building, a path from each front door, the trees, rocks,
  bushes and grass around all of them. It is rebuilt only when it changes (the ground's JSON,
  the pads or the paths): an edit inside a house keeps it.
* ``real``: one building generated for real (``generator.generate_house``: the AIG_House
  collection, the objects the construction animation animates) instead of an instance;
  ``frame``: draw the site in that building's coordinates (it stands at the origin, so the
  animation of one building among the others works as for a house alone).
"""

from __future__ import annotations

import hashlib
import json
import math
from typing import Dict, Optional

import bpy
from mathutils import Matrix, Vector

from ..model import siteplan as model

SITE = "AIG_SitePlan"
SOURCES = "AIG_SitePlanSources"
GROUND = "AIG_SiteGround"
ASSETS = "AIG_Assets_siteplan"

#: key of a house -> name of its source collection (between calls: the live link)
_cache: Dict[str, str] = {}
_state = {"env": None, "count": 0}


def _collection(name: str, scene=None) -> "bpy.types.Collection":
    coll = bpy.data.collections.get(name)
    if coll is None:
        coll = bpy.data.collections.new(name)
    if scene is not None and coll.name not in {c.name for c in scene.collection.children}:
        scene.collection.children.link(coll)
    return coll


def _rename_tree(coll, prefix: str) -> None:
    for child in list(coll.children):
        _rename_tree(child, prefix)
    coll.name = prefix + coll.name


def _generate_source(house, name: str, scene) -> "bpy.types.Collection":
    """Generate ``house`` (no environment) and keep it as the collection ``name``, out of the
    scene, its instances placed by the house's own origin."""
    from . import common, generator

    generator.generate_house(house, scene=scene, environment=False, validate=False)
    coll = bpy.data.collections[common.HOUSE_COLLECTION]
    scene.collection.children.unlink(coll)
    _rename_tree(coll, name + "_")
    _collection(SOURCES).children.link(coll)
    coll.instance_offset = (0.0, 0.0, 0.0)
    return coll


def _purge(name: str) -> None:
    from . import common

    coll = bpy.data.collections.get(name)
    if coll is not None:
        common.purge_collection(coll)  # (its children too)


def placement(b) -> Matrix:
    """The building's matrix on the site: translate (x, y), turn ``rotation`` about z."""
    return Matrix.Translation((float(b.x), float(b.y), 0.0)) @ Matrix.Rotation(
        math.radians(float(b.rotation)), 4, "Z")


def clear_site(keep_cache: bool = False) -> None:
    """Remove the site (its instances, ground and, unless ``keep_cache``, the cached houses)."""
    for name in (SITE, GROUND, ASSETS):
        _purge(name)
    if not keep_cache:
        _purge(SOURCES)
        _cache.clear()
    _state["env"] = None


def env_key(plan, lay) -> str:
    """What the ground depends on: its JSON, the pads and the paths."""
    g = plan.ground
    data = {"terrain": g.terrain.to_dict(), "trees": g.tree_count, "seed": g.seed,
            "margin": g.terrain_margin,
            "pads": [[round(p[k], 4) for k in ("x", "y", "width", "depth", "rotation")] for p in lay.pads()],
            "paths": [[[round(x, 3), round(y, 3)] for x, y in p] for p in lay.paths]}
    return hashlib.sha1(json.dumps(data, sort_keys=True).encode()).hexdigest()[:16]


def _build_ground(plan, lay, frame: Matrix, scene) -> list:
    """Terrain, paths, props, woods and grass of the site (blender/environment, unchanged)."""
    import copy

    from ..environment import assets as assets_mod
    from ..environment import terrain as terrain_mod
    from ..environment import vegetation as vegetation_mod
    from ..materials import nodes as nd
    from . import common

    _purge(GROUND)
    _purge(ASSETS)
    coll = _collection(GROUND, scene)
    protos = assets_mod.build_assets()
    root = bpy.data.collections.get(common.ASSETS_COLLECTION)
    if root is not None:  # generate_house of the next edited building purges AIG_Assets
        root.name = ASSETS
    g = plan.ground
    terrain = terrain_mod.build_terrain(g, coll=coll, layout=lay)
    objects = [terrain, terrain_mod.build_far_ground(g, coll=coll, layout=lay)]
    paths = []
    for p in lay.paths:
        one = copy.copy(lay)
        one.path = p
        obj = terrain_mod.build_path(g, coll=coll, layout=one)
        if obj is not None:
            paths.append(obj)
    objects += paths
    # the props as Geometry Nodes instances, never realized (#30: a village's thousands of them)
    props = vegetation_mod._points("AIG_vegetation", lay.props(), protos["props"], coll, realize=False)
    props["aig_type"] = "vegetation"
    objects.append(props)
    objects.append(vegetation_mod.build_forest(g, protos["props"], coll=coll, layout=lay))
    if g.terrain.grass:
        mod = vegetation_mod.add_grass(terrain, protos, path=paths[0] if paths else None, layout=lay,
                                       seed=g.seed)
        # the pads are flat and grass-free through the terrain's zones (SiteLayout.grass), not a
        # single box (that would be the box of the whole village)
        nd.set_modifier_input(mod, "Pad Min", (1e6, 1e6, -100.0))
        nd.set_modifier_input(mod, "Pad Max", (1e6 + 0.1, 1e6 + 0.1, 100.0))
    for obj in objects:
        if obj is not None:
            obj.matrix_world = frame @ obj.matrix_world
            obj["aig_site"] = "ground"
    return [o for o in objects if o is not None]


def generate_site(plan, scene=None, environment: bool = True, real: Optional[str] = None,
                  frame: Optional[str] = None) -> Dict:
    """Build the site plan (2+ buildings). Return what it did: generated / reused / purged
    sources, instances, whether the ground was rebuilt."""
    from ..animation import animate as animate_mod
    from ..environment.site_layout import SiteLayout
    from . import common, generator

    scene = scene or bpy.context.scene
    if plan.single:
        raise ValueError("a site of one building is a house: generator.generate_house")
    stats = {"buildings": len(plan.buildings), "generated": 0, "reused": 0, "purged": 0,
             "instances": 0, "ground": "kept", "real": None}
    animate_mod.clear_animation(scene)
    common.clear_house(scene)  # a house of before (or the real building of before)
    origin = Matrix.Identity(4)
    if frame is not None:
        origin = placement(plan.building(frame)).inverted()
    real_b = plan.building(real) if real is not None else None
    wanted = {}
    for b in plan.buildings:
        if b is not real_b:
            wanted.setdefault(model.key(b.house), b)
    for k in list(_cache):
        if k not in wanted or bpy.data.collections.get(_cache[k]) is None:
            if bpy.data.collections.get(_cache[k]) is not None:
                _purge(_cache[k])
                stats["purged"] += 1
            del _cache[k]
    for k, b in wanted.items():
        if k in _cache:
            stats["reused"] += 1
            continue
        _state["count"] += 1
        name = "AIG_SiteHouse_%d" % _state["count"]
        _generate_source(b.house, name, scene)
        _cache[k] = name + "_" + common.HOUSE_COLLECTION
        stats["generated"] += 1
    # the instances: cheap, always made again
    _purge(SITE)
    site = _collection(SITE, scene)
    for b in plan.buildings:
        if b is real_b:
            continue
        k = model.key(b.house)
        empty = bpy.data.objects.new("AIG_building_%s" % b.id, None)
        empty.instance_type = "COLLECTION"
        empty.instance_collection = bpy.data.collections[_cache[k]]
        empty.matrix_world = origin @ placement(b)
        empty["aig_building"] = b.id
        empty["aig_key"] = k
        site.objects.link(empty)
        stats["instances"] += 1
    if real_b is not None:  # for real, where the animation finds it (AIG_House)
        house = plan.standalone(real_b.id)
        generator.generate_house(house, scene=scene, environment=False, validate=False)
        coll = bpy.data.collections.get(common.HOUSE_COLLECTION)
        frame_m = origin @ placement(real_b)
        if coll is not None and frame_m != Matrix.Identity(4):
            for obj in coll.all_objects:
                if obj.parent is None:
                    obj.matrix_world = frame_m @ obj.matrix_world
        stats["real"] = real_b.id
    if environment:
        lay = SiteLayout(plan)
        k = env_key(plan, lay) + ("" if frame is None else "@" + frame)
        if k != _state["env"] or bpy.data.collections.get(GROUND) is None or \
                not bpy.data.collections[GROUND].objects:
            _build_ground(plan, lay, origin, scene)
            _state["env"] = k
            stats["ground"] = "built"
    else:
        _purge(GROUND)
        _state["env"] = None
    scene[generator.SCENE_KEY] = plan.to_json()
    return stats


def site_box(plan, frame: Optional[str] = None):
    """(low, high, centre) of the buildings, in the coordinates of ``frame`` (a building) or
    of the site."""
    lo = Vector((math.inf, math.inf, 0.0))
    hi = Vector((-math.inf, -math.inf, 0.0))
    to = placement(plan.building(frame)).inverted() if frame is not None else Matrix.Identity(4)
    for b in plan.buildings:
        x0, y0, x1, y1 = b.house.footprint()
        over = max(0.0, float(b.house.roof.overhang))
        top = float(b.house.total_height) + float(b.house.roof_height())
        m = to @ placement(b)
        for px, py in ((x0 - over, y0 - over), (x1 + over, y0 - over), (x1 + over, y1 + over),
                       (x0 - over, y1 + over)):
            p = m @ Vector((px, py, 0.0))
            lo.x, lo.y = min(lo.x, p.x), min(lo.y, p.y)
            hi.x, hi.y = max(hi.x, p.x), max(hi.y, p.y)
        hi.z = max(hi.z, top)
    return lo, hi, (lo + hi) / 2.0


def setup_site_camera(plan, scene=None, angle_deg: Optional[float] = None, zoom: float = 1.0,
                      frame: Optional[str] = None) -> Dict:
    """The 3/4 view of the whole site (from the south-west, like a house alone) and the sun."""
    from ..environment import layout as layout_mod
    from ..environment import lighting
    from . import common

    scene = scene or bpy.context.scene
    coll = common.get_subcollection("Rig", scene)
    lo, hi, centre = site_box(plan, frame)
    centre.z = hi.z / 2.0
    radius = max((Vector((hi.x, hi.y, hi.z)) - Vector((lo.x, lo.y, 0.0))).length / 2.0, 1.0)
    cam_data = bpy.data.cameras.get("AIG_Camera") or bpy.data.cameras.new("AIG_Camera")
    cam_data.lens = layout_mod.CAMERA_LENS
    cam_data.sensor_width = layout_mod.CAMERA_SENSOR
    cam_data.clip_end = max(1000.0, radius * 8.0)
    cam = bpy.data.objects.get("AIG_Camera") or bpy.data.objects.new("AIG_Camera", cam_data)
    common.link(cam, coll)
    cam.parent = None
    cam.matrix_parent_inverse = Matrix.Identity(4)
    aspect = scene.render.resolution_y / max(1, scene.render.resolution_x)
    distance = layout_mod.camera_distance(radius, aspect, zoom)
    azimuth = math.atan2(layout_mod.VIEW[1], layout_mod.VIEW[0])
    elevation = math.radians(angle_deg if angle_deg is not None else layout_mod.CAMERA_ELEVATION)
    direction = Vector((math.cos(elevation) * math.cos(azimuth),
                        math.cos(elevation) * math.sin(azimuth), math.sin(elevation)))
    cam.location = centre + direction * distance
    cam.rotation_euler = (centre - cam.location).to_track_quat("-Z", "Y").to_euler()
    cam["aig_centre"] = tuple(centre)
    scene.camera = cam
    sun = lighting.setup_lighting(scene, centre, radius, coll)
    return {"camera": cam, "sun": sun}
