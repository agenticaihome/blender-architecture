"""Roof tiles (README section 13): individual tiles, small variations, soft edges.

The roof slab of :mod:`blender.geometry.roof` gets the ``AIG_RoofTiles``
Geometry Nodes modifier: rows of rounded tiles laid on its top face, from the
eave up to the ridge, every row shifted by half a tile, each tile a little
different (width, tilt, turn, shade). Like the stones, the tiles are realized
inside the modifier: one object per slab, regenerated with the roof.

The slab is built in world coordinates, so the generator passes the frame of
its top face (origin at the ridge, ``Along`` the ridge, ``Down`` the slope,
``Up`` its normal) as inputs of the modifier.
"""

from __future__ import annotations

from typing import Optional, Sequence

import bpy

from . import nodes as nd

GROUP = "AIG_RoofTiles"

#: dark, mid, light per style; the default is terracotta.
TILE_COLORS = {
    "default": ((0.28, 0.065, 0.035, 1.0), (0.42, 0.11, 0.055, 1.0), (0.55, 0.19, 0.09, 1.0)),
    "medieval": ((0.045, 0.05, 0.06, 1.0), (0.08, 0.09, 0.105, 1.0), (0.13, 0.14, 0.16, 1.0)),
    "modern": ((0.035, 0.035, 0.04, 1.0), (0.06, 0.06, 0.065, 1.0), (0.10, 0.10, 0.105, 1.0)),
    "scandinavian": ((0.03, 0.025, 0.025, 1.0), (0.05, 0.045, 0.045, 1.0), (0.08, 0.07, 0.07, 1.0)),
    "fantasy": ((0.10, 0.18, 0.40, 1.0), (0.16, 0.28, 0.55, 1.0), (0.26, 0.40, 0.68, 1.0)),
}


def colors(style: Optional[str]):
    return TILE_COLORS.get(style or "default", TILE_COLORS["default"])


def build(mat, style: Optional[str] = None, ridge: bool = False) -> None:
    """``ROOF``: a shade per tile (``aig_tint``) plus a soft mottling."""
    dark, mid, light = colors(style)
    g = nd.Graph(mat.node_tree)
    tint = g.out(g.node("ShaderNodeAttribute", {"attribute_name": "aig_tint",
                                                 "attribute_type": "GEOMETRY"}), "Factor")
    if ridge:
        tint = 0.15
    color = g.ramp(tint, [(0.0, dark), (0.5, mid), (1.0, light)])
    coords = g.out(g.node("ShaderNodeTexCoord"), "Object")
    noise = g.node("ShaderNodeTexNoise", Vector=coords, Scale=11.0, Detail=2.0)
    color = g.mix_color(g.math("MULTIPLY", g.out(noise, "Factor"), 0.3), color,
                        (0.0, 0.0, 0.0, 1.0), "OVERLAY")
    nd.principled(g, color, roughness=0.62,
                  normal=nd.bump(g, g.out(noise, "Factor"), strength=0.15, distance=0.01))


def tile_group() -> "bpy.types.GeometryNodeTree":
    existing = bpy.data.node_groups.get(GROUP)
    if existing is not None:
        return existing
    tree = nd.new_geometry_group(GROUP)
    for name, default in (("Origin", (0.0, 0.0, 0.0)), ("Along", (1.0, 0.0, 0.0)),
                          ("Down", (0.0, -1.0, 0.0)), ("Up", (0.0, 0.0, 1.0)),
                          ("Rotation", (0.0, 0.0, 0.0))):
        nd.add_input(tree, name, "NodeSocketVector", default)
    nd.add_input(tree, "Width", "NodeSocketFloat", 10.0, 0.0)
    nd.add_input(tree, "Slope", "NodeSocketFloat", 5.0, 0.0)
    nd.add_input(tree, "Tile Width", "NodeSocketFloat", 0.44, 0.05, 2.0)
    nd.add_input(tree, "Tile Length", "NodeSocketFloat", 0.52, 0.05, 2.0)
    nd.add_input(tree, "Course", "NodeSocketFloat", 0.34, 0.05, 2.0)
    nd.add_input(tree, "Seed", "NodeSocketInt", 0)
    nd.add_input(tree, "Material", "NodeSocketMaterial")
    nd.add_input(tree, "Detail", "NodeSocketInt", 1, 0, 3)
    # Clip: drop the tiles that are not over the slab (a triangle or a trapezoid of a hip roof,
    # docs/FREE_FORM.md): a ray down from each tile must hit the slab
    nd.add_input(tree, "Clip", "NodeSocketBool", False)

    g = nd.Graph(tree)
    inp = g.node("NodeGroupInput")
    out = g.node("NodeGroupOutput")
    get = lambda name: g.out(inp, name)  # noqa: E731
    width, slope = get("Width"), get("Slope")
    tile_w, tile_l, course = get("Tile Width"), get("Tile Length"), get("Course")
    seed = get("Seed")

    columns = g.math("MAXIMUM", g.math("ROUND", g.math("DIVIDE", width, tile_w)), 1.0)
    step = g.math("DIVIDE", width, columns)          # actual tile pitch along the ridge
    per_row = g.math("ADD", columns, 1.0)
    first = g.math("SUBTRACT", slope, g.math("MULTIPLY", tile_l, 0.45))  # eave row centre
    # rows from the eave up to the ridge; the spacing is adjusted so that the top row
    # ends exactly at the ridge (under the ridge cap)
    climb = g.math("MAXIMUM", g.math("SUBTRACT", first, g.math("MULTIPLY", tile_l, 0.5)), 0.01)
    gaps = g.math("MAXIMUM", g.math("CEIL", g.math("DIVIDE", climb, course)), 1.0)
    course = g.math("DIVIDE", climb, gaps)
    rows = g.math("ADD", gaps, 1.0)
    count = g.math("MULTIPLY", per_row, rows)

    index = g.out(g.node("GeometryNodeInputIndex"))
    col = g.math("FLOORED_MODULO", index, per_row)
    row = g.math("FLOOR", g.math("DIVIDE", index, per_row))
    odd = g.math("FLOORED_MODULO", row, 2.0)
    # even rows: centres at (col + 0.5) * step; odd rows: col * step (half tiles at the verges)
    u = g.math("MULTIPLY", g.math("ADD", col, g.math("SUBTRACT", 0.5, g.math("MULTIPLY", odd, 0.5))),
               step)
    u = g.math("ADD", u, g.math("MULTIPLY", g.random("FLOAT", -0.03, 0.03, g.math("ADD", seed, 1)),
                                step))
    v = g.math("SUBTRACT", first, g.math("MULTIPLY", row, course))
    lift = g.math("ADD", 0.018, g.random("FLOAT", -0.004, 0.004, g.math("ADD", seed, 2)))
    position = g.vmath("ADD", get("Origin"), g.vmath("ADD", g.vmath("SCALE", get("Along"), scale=u),
                       g.vmath("ADD", g.vmath("SCALE", get("Down"), scale=v),
                               g.vmath("SCALE", get("Up"), scale=lift))))
    points = g.node("GeometryNodePoints", Count=count, Position=position)
    # drop the extra tile of the even rows and the tiles above the ridge
    extra = g.out(g.node("FunctionNodeCompare", {"data_type": "FLOAT", "operation": "GREATER_THAN"},
                         A=g.math("ADD", col, g.math("MULTIPLY", odd, -1.0)),
                         B=g.math("SUBTRACT", columns, 0.5)))
    extra = g.out(g.node("FunctionNodeBooleanMath", {"operation": "AND"}, Boolean=extra,
                         Boolean_001=g.out(g.node("FunctionNodeCompare",
                                                  {"data_type": "FLOAT", "operation": "LESS_THAN"},
                                                  A=odd, B=0.5))))
    above = g.out(g.node("FunctionNodeCompare", {"data_type": "FLOAT", "operation": "LESS_THAN"},
                         A=v, B=g.math("MULTIPLY", tile_l, 0.45)))
    drop = g.out(g.node("FunctionNodeBooleanMath", {"operation": "OR"}, Boolean=extra,
                        Boolean_001=above))
    ray = g.node("GeometryNodeRaycast", Target__Geometry=g.out(inp, "Geometry"),
                 Source__Position=g.vmath("ADD", g.out(g.node("GeometryNodeInputPosition")),
                                          g.vmath("SCALE", get("Up"), scale=0.5)),
                 Ray__Direction=g.vmath("SCALE", get("Up"), scale=-1.0), Ray__Length=1.5)
    missed = g.out(g.node("FunctionNodeBooleanMath", {"operation": "NOT"},
                          Boolean=g.out(ray, "Is Hit")))
    off = g.out(g.node("FunctionNodeBooleanMath", {"operation": "AND"}, Boolean=get("Clip"),
                       Boolean_001=missed))
    drop = g.out(g.node("FunctionNodeBooleanMath", {"operation": "OR"}, Boolean=drop,
                        Boolean_001=off))
    points = g.node("GeometryNodeDeleteGeometry", Geometry=g.out(points), Selection=drop)
    tint = g.random("FLOAT", 0.0, 1.0, g.math("ADD", seed, 3))
    points = g.node("GeometryNodeStoreNamedAttribute", {"data_type": "FLOAT", "domain": "POINT"},
                    Geometry=g.out(points), Name="aig_tint", Value=tint)

    box = g.node("GeometryNodeMeshCube", Size=(1.12, 1.08, 1.3), Vertices__X=3, Vertices__Y=3, Vertices__Z=2)
    tile = g.node("GeometryNodeSubdivisionSurface", Mesh=g.out(box, "Mesh"), Level=get("Detail"))
    scale = g.xyz(g.math("MULTIPLY", step, g.random("FLOAT", 0.88, 0.96, g.math("ADD", seed, 4))),
                  tile_l, g.random("FLOAT", 0.035, 0.045, g.math("ADD", seed, 5)))
    base = g.out(g.node("FunctionNodeEulerToRotation", Euler=get("Rotation")))
    instances = g.node("GeometryNodeInstanceOnPoints", Points=g.out(points), Instance=g.out(tile),
                       Rotation=base, Scale=scale)
    # lower edge lifted onto the row below, plus a small random tilt and turn
    wobble = g.xyz(g.random("FLOAT", 0.06, 0.10, g.math("ADD", seed, 6)),
                   g.random("FLOAT", -0.04, 0.04, g.math("ADD", seed, 7)),
                   g.random("FLOAT", -0.045, 0.045, g.math("ADD", seed, 8)))
    instances = g.node("GeometryNodeRotateInstances", Instances=g.out(instances),
                       Rotation=g.out(g.node("FunctionNodeEulerToRotation", Euler=wobble)),
                       Local__Space=True)
    real = g.node("GeometryNodeRealizeInstances", Geometry=g.out(instances))
    real = g.node("GeometryNodeSetShadeSmooth", Geometry=g.out(real), Shade__Smooth=True)
    real = g.node("GeometryNodeSetMaterial", Geometry=g.out(real), Material=g.out(inp, "Material"))
    joined = g.node("GeometryNodeJoinGeometry")
    g.links.new(g.out(inp, "Geometry"), joined.inputs[0])
    g.links.new(g.out(real), joined.inputs[0])
    g.links.new(g.out(joined), out.inputs[0])
    return tree


def add_tiles(
    obj: "bpy.types.Object",
    material: "bpy.types.Material",
    origin: Sequence[float],
    along: Sequence[float],
    down: Sequence[float],
    up: Sequence[float],
    rotation: Sequence[float],
    width: float,
    slope: float,
    seed: int = 0,
    clip: bool = False,
) -> "bpy.types.Modifier":
    mod = obj.modifiers.new(name="AIG_Tiles", type="NODES")
    mod.node_group = tile_group()
    nd.set_modifier_input(mod, "Material", material)
    for name, value in (("Origin", origin), ("Along", along), ("Down", down), ("Up", up),
                        ("Rotation", rotation)):
        nd.set_modifier_input(mod, name, tuple(float(v) for v in value))
    nd.set_modifier_input(mod, "Width", float(width))
    nd.set_modifier_input(mod, "Slope", float(slope))
    nd.set_modifier_input(mod, "Seed", int(seed))
    if clip:
        nd.set_modifier_input(mod, "Clip", True)
    return mod
