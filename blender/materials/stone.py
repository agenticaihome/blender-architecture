"""Stone (README sections 9 and 13): stone walls with Geometry Nodes, and the stone shaders.

Two ways to show stone, both regenerated from the model:

* ``STONE`` - a shader only: irregular stones with mortar joints drawn on a flat
  wall (Voronoi cells). Cheap; it is the wall material of the cottage and
  medieval styles.
* ``stone_walls`` on - real stones. :func:`add_stone_wall` puts the
  ``AIG_StoneWall`` Geometry Nodes modifier on the wall mesh:

      Wall -> Geometry Nodes -> Stone distribution -> Single optimized mesh

  The modifier lays stones in courses on the outward face (and on the two ends,
  the corner stones) of the wall it is on. Every stone is a rounded box of a
  different size, slightly rotated, with a different shade (``aig_tint``) and a
  little noise on its surface; the wall underneath is the mortar of the joints.
  Openings need no special case: a stone is only kept where rays hit the wall,
  so there are no stones in the holes. The stones are realized inside the
  modifier: still ONE object per wall, no object per stone, and changing the
  wall (or its openings) regenerates them.
"""

from __future__ import annotations

from typing import Optional, Sequence

import bpy

from . import nodes as nd

GROUP = "AIG_StoneWall"

#: Stone colours (dark, mid, light) per style; the default is warm sandstone.
STONE_COLORS = {
    # linear values: sRGB ~ (105, 95, 82), (150, 135, 115), (185, 172, 150)
    "default": ((0.14, 0.11, 0.085, 1.0), (0.30, 0.24, 0.17, 1.0), (0.48, 0.41, 0.30, 1.0)),
    "medieval": ((0.09, 0.09, 0.09, 1.0), (0.18, 0.18, 0.17, 1.0), (0.32, 0.31, 0.29, 1.0)),
}
MORTAR_COLOR = (0.11, 0.10, 0.085, 1.0)


def colors(style: Optional[str]):
    return STONE_COLORS.get(style or "default", STONE_COLORS["default"])


# ---------------------------------------------------------------------------
# shaders
# ---------------------------------------------------------------------------


def _object_coords(g: nd.Graph):
    return g.out(g.node("ShaderNodeTexCoord"), "Object")


def _mottle(g: nd.Graph, color, coords, scale=6.0, amount=0.25):
    """Darken/lighten ``color`` with a soft noise, so no surface is a flat colour."""
    noise = g.node("ShaderNodeTexNoise", Vector=coords, Scale=scale, Detail=3.0)
    factor = g.math("MULTIPLY", g.out(noise, "Factor"), amount)
    return g.mix_color(factor, color, (0.0, 0.0, 0.0, 1.0), "OVERLAY"), noise


def build_masonry(mat, style: Optional[str] = None) -> None:
    """``STONE``: stones and mortar joints drawn by the shader (a flat wall)."""
    dark, mid, light = colors(style)
    g = nd.Graph(mat.node_tree)
    coords = _object_coords(g)
    # Wider than tall: courses of stones. Object space, so the pattern follows the wall.
    mapped = g.out(g.node("ShaderNodeMapping", Vector=coords, Scale=(2.1, 2.1, 3.4)))
    cells = g.node("ShaderNodeTexVoronoi", {"feature": "F1"}, Vector=mapped, Scale=1.0, Randomness=0.85)
    edges = g.node(
        "ShaderNodeTexVoronoi", {"feature": "DISTANCE_TO_EDGE"}, Vector=mapped, Scale=1.0,
        Randomness=0.85,
    )
    shade = g.split(g.out(cells, "Color"))[0]
    stone = g.ramp(shade, [(0.0, dark), (0.5, mid), (1.0, light)])
    stone, noise = _mottle(g, stone, coords, scale=9.0, amount=0.35)
    edge = g.out(edges, "Distance")
    joint = g.out(g.node("ShaderNodeMapRange", Value=edge, From__Min=0.025, From__Max=0.06,
                         To__Min=1.0, To__Max=0.0))
    color = g.mix_color(joint, stone, MORTAR_COLOR)
    height = g.math("ADD", g.out(g.node("ShaderNodeMapRange", Value=edge, From__Min=0.0,
                                         From__Max=0.12)),
                    g.math("MULTIPLY", g.out(noise, "Factor"), 0.15))
    nd.principled(g, color, roughness=0.9, normal=nd.bump(g, height, strength=0.55, distance=0.03))


def build_block(mat, style: Optional[str] = None) -> None:
    """``STONE_BLOCK``: the real stones of the Geometry Nodes; a shade per stone."""
    dark, mid, light = colors(style)
    g = nd.Graph(mat.node_tree)
    tint = g.out(g.node("ShaderNodeAttribute", {"attribute_name": "aig_tint",
                                                 "attribute_type": "GEOMETRY"}), "Factor")
    stone = g.ramp(tint, [(0.0, dark), (0.55, mid), (1.0, light)])
    coords = _object_coords(g)
    stone, noise = _mottle(g, stone, coords, scale=7.0, amount=0.3)
    height = g.out(noise, "Factor")
    nd.principled(g, stone, roughness=0.85, normal=nd.bump(g, height, strength=0.25, distance=0.02))


def build_mortar(mat, style: Optional[str] = None) -> None:
    """``MORTAR``: the wall under the stones, seen in the joints."""
    g = nd.Graph(mat.node_tree)
    color, noise = _mottle(g, MORTAR_COLOR, _object_coords(g), scale=14.0, amount=0.2)
    nd.principled(g, color, roughness=0.95,
                  normal=nd.bump(g, g.out(noise, "Factor"), strength=0.2, distance=0.01))


# ---------------------------------------------------------------------------
# the Geometry Nodes group
# ---------------------------------------------------------------------------


def _face_stones(g: nd.Graph, geo, normal, length, course, depth, seed, detail, stagger, bbox,
                 side_check, salt):
    """Stones in courses on the face of ``geo`` whose outward normal is ``normal``.

    ``normal`` is an axis of the object (local space). The face is spanned by the
    horizontal tangent ``u = normalize(Z x normal)`` and Z; the lattice covers the
    bounding box and rays (from outside, along ``-normal``) keep the points that
    land on the mesh.
    """
    lo, hi = g.out(bbox, "Min"), g.out(bbox, "Max")
    size = g.vmath("SUBTRACT", hi, lo)
    centre = g.vmath("SCALE", g.vmath("ADD", hi, lo), scale=0.5)
    cx, cy, _ = g.split(centre)
    _, _, lo_z = g.split(lo)
    _, _, height = g.split(size)
    tangent = g.vmath("NORMALIZE", g.vmath("CROSS_PRODUCT", g.xyz(0, 0, 1), normal))
    half_n = g.math("MULTIPLY", g.vmath("DOT_PRODUCT", size, g.vmath("ABSOLUTE", normal)), 0.5)
    span = g.vmath("DOT_PRODUCT", size, g.vmath("ABSOLUTE", tangent))
    if length is None:  # an end: one stone across the whole thickness, wrapping the corners
        length = g.math("ADD", span, g.math("MULTIPLY", depth, 2.0))
        columns = 1.0
    else:
        columns = g.math("ADD", g.math("CEIL", g.math("DIVIDE", span, length)), 1.0)
    rows = g.math("CEIL", g.math("DIVIDE", height, course))
    count = g.math("MULTIPLY", columns, rows)

    index = g.out(g.node("GeometryNodeInputIndex"))
    col = g.math("FLOORED_MODULO", index, columns)
    row = g.math("FLOOR", g.math("DIVIDE", index, columns))
    shift = g.math("MULTIPLY", g.math("FLOORED_MODULO", row, 2.0), 0.5 if stagger else 0.0)
    jitter_u = g.math("MULTIPLY", g.random("FLOAT", -0.12, 0.12, g.math("ADD", seed, salt + 1), index),
                      length)
    jitter_z = g.math("MULTIPLY", g.random("FLOAT", -0.07, 0.07, g.math("ADD", seed, salt + 2), index),
                      course)
    if stagger:
        u = g.math("ADD", g.math("MULTIPLY", span, -0.5),
                   g.math("ADD", g.math("MULTIPLY", g.math("ADD", col, shift), length), jitter_u))
    else:
        u = g.math("MULTIPLY", jitter_u, 0.3)
    z = g.math("ADD", lo_z, g.math("ADD", g.math("MULTIPLY", g.math("ADD", row, 0.5), course),
                                   jitter_z))
    plane = g.vmath("ADD", g.xyz(cx, cy, 0.0), g.vmath("SCALE", normal, scale=half_n))
    position = g.vmath("ADD", g.vmath("ADD", plane, g.vmath("SCALE", tangent, scale=u)),
                       g.xyz(0.0, 0.0, z))
    points = g.node("GeometryNodePoints", Count=count, Position=position)

    # keep the points that land on the face: the centre and both sides of the stone
    here = g.out(g.node("GeometryNodeInputPosition"))
    outward = g.vmath("SCALE", normal, scale=0.3)
    back = g.vmath("SCALE", normal, scale=-1.0)
    hit = None
    offsets = (0.0, -side_check, side_check) if side_check else (0.0,)
    for offset in offsets:
        source = g.vmath("ADD", g.vmath("ADD", here, outward),
                         g.vmath("SCALE", tangent, scale=g.math("MULTIPLY", length, offset)))
        ray = g.node("GeometryNodeRaycast", Target__Geometry=geo, Source__Position=source,
                     Ray__Direction=back, Ray__Length=0.32)
        is_hit = g.out(ray, "Is Hit")
        hit = is_hit if hit is None else g.out(g.node("FunctionNodeBooleanMath",
                                                      {"operation": "AND"},
                                                      Boolean=hit, Boolean_001=is_hit))
    keep = g.out(g.node("FunctionNodeBooleanMath", {"operation": "NOT"}, Boolean=hit))
    points = g.node("GeometryNodeDeleteGeometry", Geometry=g.out(points), Selection=keep)

    # stones: a rounded box, partly sunk in the wall so only `depth` stands out
    sink = 0.16
    points = g.node("GeometryNodeSetPosition", Geometry=g.out(points),
                    Offset=g.vmath("SCALE", normal, scale=g.math("SUBTRACT", depth, sink / 2.0)))
    tint = g.random("FLOAT", 0.0, 1.0, g.math("ADD", seed, salt + 3))
    points = g.node("GeometryNodeStoreNamedAttribute", {"data_type": "FLOAT", "domain": "POINT"},
                    Geometry=g.out(points), Name="aig_tint", Value=tint)
    box = g.node("GeometryNodeMeshCube", Size=(1.12, 1.12, 1.12), Vertices__X=3, Vertices__Y=3,
                 Vertices__Z=3)
    stone = g.node("GeometryNodeSubdivisionSurface", Mesh=g.out(box, "Mesh"), Level=detail)
    along = g.math("MULTIPLY", length, g.random("FLOAT", 0.78, 0.98, g.math("ADD", seed, salt + 4)))
    tall = g.math("MULTIPLY", course, g.random("FLOAT", 0.72, 0.9, g.math("ADD", seed, salt + 5)))
    scale = g.vmath("ADD", g.vmath("SCALE", g.vmath("ABSOLUTE", tangent), scale=along),
                    g.vmath("ADD", g.xyz(0.0, 0.0, tall),
                            g.vmath("SCALE", g.vmath("ABSOLUTE", normal), scale=sink)))
    spin = g.vmath("SCALE", normal, scale=g.random("FLOAT", -0.09, 0.09, g.math("ADD", seed, salt + 6)))
    rotation = g.out(g.node("FunctionNodeEulerToRotation", Euler=spin))
    return g.node("GeometryNodeInstanceOnPoints", Points=g.out(points), Instance=g.out(stone),
                  Rotation=rotation, Scale=scale)


def stone_group() -> "bpy.types.GeometryNodeTree":
    """The ``AIG_StoneWall`` node group (built once per file, shared by every wall)."""
    existing = bpy.data.node_groups.get(GROUP)
    if existing is not None:
        return existing
    tree = nd.new_geometry_group(GROUP)
    nd.add_input(tree, "Outward", "NodeSocketVector", (0.0, -1.0, 0.0))
    nd.add_input(tree, "Stone Length", "NodeSocketFloat", 0.6, 0.08, 5.0)
    nd.add_input(tree, "Course Height", "NodeSocketFloat", 0.33, 0.05, 2.0)
    nd.add_input(tree, "Depth", "NodeSocketFloat", 0.05, 0.0, 0.2)
    nd.add_input(tree, "Ends", "NodeSocketBool", True)
    nd.add_input(tree, "Seed", "NodeSocketInt", 0)
    nd.add_input(tree, "Material", "NodeSocketMaterial")
    nd.add_input(tree, "Detail", "NodeSocketInt", 2, 0, 3)

    g = nd.Graph(tree)
    inp = g.node("NodeGroupInput")
    out = g.node("NodeGroupOutput")
    geo = g.out(inp, "Geometry")
    normal = g.out(inp, "Outward")
    length, course = g.out(inp, "Stone Length"), g.out(inp, "Course Height")
    depth, seed, detail = g.out(inp, "Depth"), g.out(inp, "Seed"), g.out(inp, "Detail")
    bbox = g.node("GeometryNodeBoundBox", Geometry=geo)

    face = _face_stones(g, geo, normal, length, course, depth, seed, detail, True, bbox, 0.3, 0)
    tangent = g.vmath("NORMALIZE", g.vmath("CROSS_PRODUCT", g.xyz(0, 0, 1), normal))
    ends = g.node("GeometryNodeJoinGeometry")
    for sign, salt in ((1.0, 10), (-1.0, 20)):
        end = _face_stones(g, geo, g.vmath("SCALE", tangent, scale=sign), None, course, depth,
                           seed, detail, False, bbox, 0.0, salt)
        g.links.new(g.out(end), ends.inputs[0])
    switch = g.node("GeometryNodeSwitch", {"input_type": "GEOMETRY"})
    g.set(switch, "Switch", g.out(inp, "Ends"))
    g.set(switch, "True", g.out(ends))
    stones = g.node("GeometryNodeJoinGeometry")
    g.links.new(g.out(face), stones.inputs[0])
    g.links.new(g.out(switch), stones.inputs[0])

    real = g.node("GeometryNodeRealizeInstances", Geometry=g.out(stones))
    noise = g.node("ShaderNodeTexNoise", Scale=4.0, Detail=2.0)
    wobble = g.vmath("SCALE", g.vmath("SUBTRACT", g.out(noise, "Color", "color"), g.xyz(0.5, 0.5, 0.5)),
                     scale=0.035)
    real = g.node("GeometryNodeSetPosition", Geometry=g.out(real), Offset=wobble)
    real = g.node("GeometryNodeSetShadeSmooth", Geometry=g.out(real), Shade__Smooth=True)
    real = g.node("GeometryNodeSetMaterial", Geometry=g.out(real), Material=g.out(inp, "Material"))

    joined = g.node("GeometryNodeJoinGeometry")
    g.links.new(geo, joined.inputs[0])
    g.links.new(g.out(real), joined.inputs[0])
    g.links.new(g.out(joined), out.inputs[0])
    return tree


def add_stone_wall(
    obj: "bpy.types.Object",
    material: "bpy.types.Material",
    outward: Sequence[float] = (0.0, -1.0, 0.0),
    seed: int = 0,
    ends: bool = True,
    detail: Optional[int] = None,
) -> "bpy.types.Modifier":
    """Put the stone-wall modifier on ``obj`` (the stones of its ``outward`` face)."""
    mod = obj.modifiers.new(name="AIG_Stone", type="NODES")
    mod.node_group = stone_group()
    nd.set_modifier_input(mod, "Material", material)
    nd.set_modifier_input(mod, "Outward", tuple(float(v) for v in outward))
    nd.set_modifier_input(mod, "Seed", int(seed))
    nd.set_modifier_input(mod, "Ends", bool(ends))
    if detail is not None:
        nd.set_modifier_input(mod, "Detail", int(detail))
    return mod
