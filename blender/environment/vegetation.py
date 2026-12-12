"""Procedural vegetation (README section 15), instanced with Geometry Nodes.

Two Geometry Nodes groups, no object per plant:

* ``AIG_Props`` - on the ``AIG_vegetation`` object, a cloud of points (one per
  tree, bush, rock, path stone and mushroom, placed by :mod:`.layout`: exactly
  ``tree_count`` trees, ``terrain.rocks`` rocks...). Each point instances its
  prototype (``aig_kind``) turned and scaled, and the instances are realized, so
  the props also go to the glTF of the web viewer.
* the same group on ``AIG_forest``, the woods around the garden (forest zones,
  none hiding the house from the camera), left as instances: cheap to render and not in the
  glTF.
* ``AIG_Grass`` - on the terrain: grass tufts and flowers scattered with the
  density of the ``aig_grass`` zone (none on the path, none under the house, less
  in the rocky zones; lower near the house). They stay instances: tens of
  thousands of tufts cost one small mesh each in Cycles (and they are not in the
  glTF: the viewer shows the green of the ground).
"""

from __future__ import annotations

from typing import Dict, List, Optional

import bpy

from ..geometry import common
from ..materials import nodes as nd
from .layout import KINDS, TREE_KINDS, Layout

PROPS_GROUP = "AIG_Props"
GRASS_GROUP = "AIG_Grass"


# ---------------------------------------------------------------------------
# props: trees, bushes, rocks, path stones, mushrooms
# ---------------------------------------------------------------------------


def props_group() -> "bpy.types.GeometryNodeTree":
    existing = bpy.data.node_groups.get(PROPS_GROUP)
    if existing is not None:
        return existing
    tree = nd.new_geometry_group(PROPS_GROUP)
    nd.add_input(tree, "Prototypes", "NodeSocketCollection")
    nd.add_input(tree, "Realize", "NodeSocketBool", True)
    # the construction animation (GROW_TREE, ADD_DECORATION): 1 = grown, 0 = not there
    nd.add_input(tree, "Grow", "NodeSocketFloat", 1.0, 0.0, 1.0)
    nd.add_input(tree, "Decorate", "NodeSocketFloat", 1.0, 0.0, 1.0)
    g = nd.Graph(tree)
    inp = g.node("NodeGroupInput")
    out = g.node("NodeGroupOutput")
    points = g.node("GeometryNodeMeshToPoints", Mesh=g.out(inp, "Geometry"))
    named = lambda name, kind="FLOAT": g.out(  # noqa: E731
        g.node("GeometryNodeInputNamedAttribute", {"data_type": kind}, Name=name), "Attribute")
    # trees and bushes grow with Grow, path stones and mushrooms with Decorate; rocks stay
    kind = named("aig_kind", "INT")
    plant = g.math("LESS_THAN", kind, KINDS.index("bush") + 0.5)
    decoration = g.math("GREATER_THAN", kind, KINDS.index("rock_b") + 0.5)
    rest = g.math("SUBTRACT", g.math("SUBTRACT", 1.0, plant), decoration)
    stage = g.math("ADD", g.math("ADD", g.math("MULTIPLY", plant, g.out(inp, "Grow")),
                                 g.math("MULTIPLY", decoration, g.out(inp, "Decorate"))), rest)
    points = g.node("GeometryNodeStoreNamedAttribute", {"data_type": "FLOAT", "domain": "POINT"},
                    Geometry=g.out(points), Name="aig_grown",
                    Value=growth(g, stage, g.random("FLOAT", 0.0, GROW_SPREAD, 71)))
    protos = g.node("GeometryNodeCollectionInfo", {"transform_space": "ORIGINAL"},
                    Collection=g.out(inp, "Prototypes"), Separate__Children=True,
                    Reset__Children=True)
    grown = named("aig_grown")
    scale = g.math("MULTIPLY", named("aig_scale"), grown)
    rotation = g.out(g.node("FunctionNodeEulerToRotation", Euler=g.xyz(0.0, 0.0, named("aig_rotation"))))
    instances = g.node("GeometryNodeInstanceOnPoints", Points=g.out(points),
                       Instance=g.out(protos), Pick__Instance=True,
                       Instance__Index=named("aig_kind", "INT"), Rotation=rotation,
                       Scale=g.xyz(scale, scale, scale))
    instances = g.node("GeometryNodeDeleteGeometry", {"domain": "INSTANCE"},
                       Geometry=g.out(instances), Selection=g.math("LESS_THAN", grown, 1e-4))
    real = g.node("GeometryNodeRealizeInstances", Geometry=g.out(instances))
    g.set(real, "Realize All", g.out(inp, "Realize"))
    g.links.new(g.out(real), out.inputs[0])
    return tree


def build_props(house, protos, coll=None, layout: Optional[Layout] = None) -> "bpy.types.Object":
    """The ``AIG_vegetation`` points (one per prop) with the ``AIG_Props`` modifier."""
    layout = layout or Layout(house)
    obj = _points("AIG_vegetation", layout.props(), protos, coll, realize=True)
    obj["aig_type"] = "vegetation"
    return obj


def build_forest(house, protos, coll=None, layout: Optional[Layout] = None) -> "bpy.types.Object":
    """``AIG_forest``: the woods around the garden, as instances (not in the glTF)."""
    layout = layout or Layout(house)
    obj = _points("AIG_forest", layout.forest_belt(), protos, coll, realize=False)
    obj["aig_type"] = "forest"
    return obj


#: how much later (of the Grow range) the last plant starts than the first
GROW_SPREAD = 0.45


def growth(g, value, delay):
    """Smoothstep of ``(value - delay) / (1 - GROW_SPREAD)``: 0 before, exactly 1 at value 1."""
    f = g.math("DIVIDE", g.math("SUBTRACT", value, delay), 1.0 - GROW_SPREAD)
    f = g.math("MINIMUM", g.math("MAXIMUM", f, 0.0), 1.0)
    return g.math("MULTIPLY", g.math("MULTIPLY", f, f), g.math("SUBTRACT", 3.0, g.math("MULTIPLY", f, 2.0)))


def _points(name, props, protos, coll, realize: bool) -> "bpy.types.Object":
    coll = coll or common.get_subcollection("Environment")
    mesh = bpy.data.meshes.new(name)
    mesh.vertices.add(len(props))
    # sunk a little (the ground between grid points is linear); path stones sit on the path
    sink = {"path_stone": -0.035}
    mesh.vertices.foreach_set(
        "co", [c for p in props for c in (p["x"], p["y"], p["z"] - sink.get(p["kind"], 0.04))])
    for attr_name, kind, key in (("aig_kind", "INT", "kind"), ("aig_scale", "FLOAT", "scale"),
                                 ("aig_rotation", "FLOAT", "rotation"),
                                 ("aig_tint", "FLOAT", "tint")):
        attr = mesh.attributes.new(attr_name, kind, "POINT")
        values = [KINDS.index(p[key]) if key == "kind" else float(p[key]) for p in props]
        attr.data.foreach_set("value", values)
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    coll.objects.link(obj)
    mod = obj.modifiers.new("AIG_Props", "NODES")
    mod.node_group = props_group()
    nd.set_modifier_input(mod, "Prototypes", protos)
    nd.set_modifier_input(mod, "Realize", bool(realize))
    obj["aig_trees"] = sum(1 for p in props if p["kind"] in TREE_KINDS)
    return obj


def prop_kinds(obj: "bpy.types.Object") -> List[str]:
    """The kind of every point of an ``AIG_vegetation`` object (for tests and summaries)."""
    attr = obj.data.attributes["aig_kind"]
    return [KINDS[d.value] for d in attr.data]


# ---------------------------------------------------------------------------
# grass and flowers on the terrain
# ---------------------------------------------------------------------------


def _scatter(g, inp, geo, density, seed, collection, height, near_factor, exclude):
    """Points on the terrain with ``density`` (a field), minus ``exclude``, instancing ``collection``."""
    points = g.node("GeometryNodeDistributePointsOnFaces", Mesh=geo, Density=density,
                    Seed=seed)
    points = g.node("GeometryNodeDeleteGeometry", Geometry=g.out(points, "Points"),
                    Selection=exclude())
    points = g.node("GeometryNodeStoreNamedAttribute", {"data_type": "FLOAT", "domain": "POINT"},
                    Geometry=g.out(points), Name="aig_grown",
                    Value=growth(g, g.out(inp, "Grow"),
                                 g.random("FLOAT", 0.0, GROW_SPREAD, g.math("ADD", seed, 9))))
    grown = g.out(g.node("GeometryNodeInputNamedAttribute", {"data_type": "FLOAT"},
                         Name="aig_grown"), "Attribute")
    protos = g.node("GeometryNodeCollectionInfo", {"transform_space": "ORIGINAL"},
                    Collection=collection, Separate__Children=True, Reset__Children=True)
    near = g.out(g.node("GeometryNodeInputNamedAttribute", {"data_type": "FLOAT"},
                        Name="aig_near"), "Attribute")
    size = g.math("MULTIPLY", g.math("MULTIPLY", height,
                                     g.random("FLOAT", 0.6, 1.35, g.math("ADD", seed, 1))),
                  g.math("SUBTRACT", 1.0, g.math("MULTIPLY", near, near_factor)))
    size = g.math("MULTIPLY", size, grown)
    tilt = g.xyz(g.random("FLOAT", -0.18, 0.18, g.math("ADD", seed, 2)),
                 g.random("FLOAT", -0.18, 0.18, g.math("ADD", seed, 3)),
                 g.random("FLOAT", 0.0, 6.283, g.math("ADD", seed, 4)))
    instances = g.node("GeometryNodeInstanceOnPoints", Points=g.out(points), Instance=g.out(protos),
                       Pick__Instance=True,
                       Instance__Index=g.random("INT", 0, 8, g.math("ADD", seed, 5)),
                       Rotation=g.out(g.node("FunctionNodeEulerToRotation", Euler=tilt)),
                       Scale=g.xyz(size, size, size))
    return g.node("GeometryNodeDeleteGeometry", {"domain": "INSTANCE"}, Geometry=g.out(instances),
                  Selection=g.math("LESS_THAN", grown, 1e-4))


def grass_group() -> "bpy.types.GeometryNodeTree":
    existing = bpy.data.node_groups.get(GRASS_GROUP)
    if existing is not None:
        return existing
    tree = nd.new_geometry_group(GRASS_GROUP)
    nd.add_input(tree, "Density", "NodeSocketFloat", 28.0, 0.0, 400.0)
    nd.add_input(tree, "Height", "NodeSocketFloat", 0.26, 0.01, 2.0)
    nd.add_input(tree, "Flowers", "NodeSocketFloat", 0.5, 0.0, 50.0)
    nd.add_input(tree, "Seed", "NodeSocketInt", 0)
    nd.add_input(tree, "Tufts", "NodeSocketCollection")
    nd.add_input(tree, "Flower Prototypes", "NodeSocketCollection")
    nd.add_input(tree, "Path", "NodeSocketObject")
    nd.add_input(tree, "Pad Min", "NodeSocketVector", (0.0, 0.0, 0.0))
    nd.add_input(tree, "Pad Max", "NodeSocketVector", (0.0, 0.0, 0.0))
    nd.add_input(tree, "Grow", "NodeSocketFloat", 1.0, 0.0, 1.0)  # GROW_GRASS
    g = nd.Graph(tree)
    inp = g.node("NodeGroupInput")
    out = g.node("NodeGroupOutput")
    geo = g.out(inp, "Geometry")
    mask = g.out(g.node("GeometryNodeInputNamedAttribute", {"data_type": "FLOAT"},
                        Name="aig_grass"), "Attribute")
    near = g.out(g.node("GeometryNodeInputNamedAttribute", {"data_type": "FLOAT"},
                        Name="aig_near"), "Attribute")
    seed = g.out(inp, "Seed")

    def exclude():
        """Under the house (the footprint box) or on the path ribbon."""
        here = g.out(g.node("GeometryNodeInputPosition"))
        x, y, _ = g.split(here)
        lo_x, lo_y, _ = g.split(g.out(inp, "Pad Min"))
        hi_x, hi_y, _ = g.split(g.out(inp, "Pad Max"))
        inside = None
        for value, low, high in ((x, lo_x, hi_x), (y, lo_y, hi_y)):
            above = g.out(g.node("FunctionNodeCompare", {"data_type": "FLOAT",
                                                         "operation": "GREATER_THAN"}, A=value, B=low))
            below = g.out(g.node("FunctionNodeCompare", {"data_type": "FLOAT",
                                                         "operation": "LESS_THAN"}, A=value, B=high))
            both = g.out(g.node("FunctionNodeBooleanMath", {"operation": "AND"}, Boolean=above,
                                Boolean_001=below))
            inside = both if inside is None else g.out(g.node(
                "FunctionNodeBooleanMath", {"operation": "AND"}, Boolean=inside, Boolean_001=both))
        path = g.node("GeometryNodeObjectInfo", {"transform_space": "RELATIVE"},
                      Object=g.out(inp, "Path"))
        reach = g.node("GeometryNodeProximity", {"target_element": "FACES"},
                       Target=g.out(path, "Geometry"), Source__Position=here)
        on_path = g.out(g.node("FunctionNodeCompare", {"data_type": "FLOAT", "operation": "LESS_THAN"},
                               A=g.out(reach, "Distance"), B=0.12))
        has_path = g.out(reach, "Is Valid")
        on_path = g.out(g.node("FunctionNodeBooleanMath", {"operation": "AND"}, Boolean=on_path,
                               Boolean_001=has_path))
        return g.out(g.node("FunctionNodeBooleanMath", {"operation": "OR"}, Boolean=inside,
                            Boolean_001=on_path))

    grass = _scatter(g, inp, geo, g.math("MULTIPLY", g.out(inp, "Density"), mask), seed,
                     g.out(inp, "Tufts"), g.out(inp, "Height"), 0.45, exclude)
    few = g.math("MULTIPLY", g.out(inp, "Flowers"),
                 g.math("MULTIPLY", mask, g.math("SUBTRACT", 1.0, g.math("MULTIPLY", near, 0.6))))
    flowers = _scatter(g, inp, geo, few, g.math("ADD", seed, 50), g.out(inp, "Flower Prototypes"),
                       g.math("MULTIPLY", g.out(inp, "Height"), 1.15), 0.3, exclude)
    joined = g.node("GeometryNodeJoinGeometry")
    for part in (geo, g.out(grass), g.out(flowers)):
        g.links.new(part, joined.inputs[0])
    g.links.new(g.out(joined), out.inputs[0])
    return tree


def add_grass(terrain, assets: Dict, path=None, layout: Optional[Layout] = None, seed: int = 0):
    """Put the ``AIG_Grass`` modifier on the terrain."""
    mod = terrain.modifiers.new("AIG_Grass", "NODES")
    mod.node_group = grass_group()
    nd.set_modifier_input(mod, "Tufts", assets["tufts"])
    nd.set_modifier_input(mod, "Flower Prototypes", assets["flowers"])
    nd.set_modifier_input(mod, "Seed", int(seed))
    if path is not None:
        nd.set_modifier_input(mod, "Path", path)
    if layout is not None:
        x0, y0, x1, y1 = layout.footprint
        nd.set_modifier_input(mod, "Pad Min", (x0 - 0.05, y0 - 0.05, -100.0))
        nd.set_modifier_input(mod, "Pad Max", (x1 + 0.05, y1 + 0.05, 100.0))
    return mod
