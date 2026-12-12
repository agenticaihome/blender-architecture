"""Materials of the environment (README sections 13-15): GRASS, GROUND, foliage, bark, rock...

Procedural like the others. The terrain material (``GRASS``) reads the zones
that :mod:`blender.environment.terrain` writes on the vertices (``aig_rocky``,
``aig_forest``, ``aig_near``) and fades to the colour of the horizon with the
distance to the camera, so the ground meets the sky softly (a little aerial
perspective, as in a diorama).
"""

from __future__ import annotations

from . import nodes as nd

#: Colours (linear) shared with the sky of :mod:`blender.environment.lighting`.
HORIZON = (0.62, 0.72, 0.80, 1.0)
ZENITH = (0.20, 0.38, 0.72, 1.0)

GRASS_DARK = (0.045, 0.11, 0.025, 1.0)
GRASS_MID = (0.07, 0.165, 0.03, 1.0)
GRASS_LIGHT = (0.15, 0.27, 0.05, 1.0)
GRASS_DRY = (0.24, 0.27, 0.08, 1.0)
EARTH = (0.13, 0.075, 0.035, 1.0)
EARTH_LIGHT = (0.24, 0.15, 0.075, 1.0)


def _attr(g: nd.Graph, name: str, kind: str = "GEOMETRY"):
    node = g.node("ShaderNodeAttribute", {"attribute_name": name, "attribute_type": kind})
    return g.out(node, "Factor")


def _coords(g: nd.Graph, kind: str = "Object"):
    return g.out(g.node("ShaderNodeTexCoord"), kind)


def _noise(g: nd.Graph, coords, scale, detail=3.0):
    return g.node("ShaderNodeTexNoise", Vector=coords, Scale=scale, Detail=detail)


def _haze(g: nd.Graph, color, near=45.0, far=320.0, amount=0.75):
    """Mix ``color`` towards the horizon with the distance to the camera."""
    distance = g.out(g.node("ShaderNodeCameraData"), "View Distance")
    factor = g.out(g.node("ShaderNodeMapRange", Value=distance, From__Min=near, From__Max=far,
                          To__Min=0.0, To__Max=amount))
    return g.mix_color(factor, color, HORIZON)


def build_ground(mat) -> None:
    """``GRASS``: the terrain. Patches of greens, drier spots, earth in rocky zones."""
    g = nd.Graph(mat.node_tree)
    coords = _coords(g)
    broad = _noise(g, coords, 0.07, 2.0)
    patches = _noise(g, coords, 0.35, 2.0)
    fine = _noise(g, coords, 6.0, 1.0)
    shade = g.math("ADD", g.math("MULTIPLY", g.out(broad, "Factor"), 0.6),
                   g.math("MULTIPLY", g.out(patches, "Factor"), 0.4))
    color = g.ramp(shade, [(0.3, GRASS_DARK), (0.55, GRASS_MID), (0.78, GRASS_LIGHT),
                           (0.95, GRASS_DRY)])
    # darker and lusher in the forest, worn and earthy in the rocky zones
    color = g.mix_color(g.math("MULTIPLY", _attr(g, "aig_forest"), 0.5), color, GRASS_DARK)
    rocky = g.math("MULTIPLY", _attr(g, "aig_rocky"),
                   g.out(g.node("ShaderNodeMapRange", Value=g.out(patches, "Factor"),
                                From__Min=0.35, From__Max=0.6)))
    color = g.mix_color(g.math("MULTIPLY", rocky, 0.8), color, EARTH)
    # the building site of the construction animation: trodden earth near the house while
    # the object's aig_bare is 1 (GROW_GRASS takes it to 0; absent = 0 = a lawn)
    ragged = g.math("MULTIPLY", g.math("SUBTRACT", g.out(_noise(g, coords, 0.6, 3.0), "Factor"), 0.5),
                    0.9)
    site = g.math("MULTIPLY", _attr(g, "aig_bare", "OBJECT"),
                  g.out(g.node("ShaderNodeMapRange", Value=g.math("ADD", _attr(g, "aig_near"), ragged),
                               From__Min=0.45, From__Max=0.75)))
    color = g.mix_color(site, color, g.ramp(g.out(fine, "Factor"), [(0.3, EARTH), (0.8, EARTH_LIGHT)]))
    color = g.mix_color(g.math("MULTIPLY", g.out(fine, "Factor"), 0.25), color,
                        (0.0, 0.0, 0.0, 1.0), "OVERLAY")
    color = _haze(g, color)
    nd.principled(g, color, roughness=0.95,
                  normal=nd.bump(g, g.out(fine, "Factor"), strength=0.25, distance=0.05))


def build_earth(mat) -> None:
    """``GROUND``: the bare earth of the path."""
    g = nd.Graph(mat.node_tree)
    coords = _coords(g)
    noise = _noise(g, coords, 2.5, 2.0)
    grain = _noise(g, coords, 25.0, 1.0)
    color = g.ramp(g.out(noise, "Factor"), [(0.35, EARTH), (0.7, EARTH_LIGHT)])
    color = _haze(g, color)
    nd.principled(g, color, roughness=1.0,
                  normal=nd.bump(g, g.out(grain, "Factor"), strength=0.35, distance=0.02))


def build_foliage(mat) -> None:
    """``FOLIAGE``: canopies and bushes; a shade per blob and per tree."""
    g = nd.Graph(mat.node_tree)
    tint = g.math("FRACT", g.math("ADD", _attr(g, "aig_tint"),
                                  g.math("MULTIPLY", _attr(g, "aig_blob"), 0.37)))
    color = g.ramp(tint, [(0.0, (0.05, 0.14, 0.03, 1.0)), (0.5, (0.10, 0.23, 0.04, 1.0)),
                          (1.0, (0.20, 0.30, 0.05, 1.0))])
    coords = _coords(g)
    noise = _noise(g, coords, 3.0, 3.0)
    color = g.mix_color(g.math("MULTIPLY", g.out(noise, "Factor"), 0.3), color,
                        (0.0, 0.0, 0.0, 1.0), "OVERLAY")
    # a little light through the leaves at grazing angles
    edge = g.out(g.node("ShaderNodeLayerWeight", Blend=0.35), "Facing")
    color = g.mix_color(g.math("MULTIPLY", edge, 0.25), color, (0.30, 0.42, 0.08, 1.0))
    nd.principled(g, color, roughness=0.8,
                  normal=nd.bump(g, g.out(noise, "Factor"), strength=0.3, distance=0.05))


def build_bark(mat) -> None:
    g = nd.Graph(mat.node_tree)
    coords = g.out(g.node("ShaderNodeMapping", Vector=_coords(g), Scale=(9.0, 9.0, 1.5)))
    noise = _noise(g, coords, 3.0, 2.0)
    color = g.ramp(g.out(noise, "Factor"), [(0.3, (0.07, 0.045, 0.03, 1.0)),
                                            (0.7, (0.17, 0.11, 0.07, 1.0))])
    nd.principled(g, color, roughness=0.9,
                  normal=nd.bump(g, g.out(noise, "Factor"), strength=0.5, distance=0.02))


def build_rock(mat) -> None:
    """``ROCK``: boulders and path stones, a shade per instance."""
    g = nd.Graph(mat.node_tree)
    tint = _attr(g, "aig_tint")
    color = g.ramp(tint, [(0.0, (0.085, 0.08, 0.07, 1.0)), (0.5, (0.15, 0.14, 0.12, 1.0)),
                          (1.0, (0.24, 0.23, 0.20, 1.0))])
    coords = _coords(g)
    noise = _noise(g, coords, 4.0, 2.0)
    color = g.mix_color(g.math("MULTIPLY", g.out(noise, "Factor"), 0.35), color,
                        (0.0, 0.0, 0.0, 1.0), "OVERLAY")
    # moss on top
    up = g.split(g.out(g.node("ShaderNodeNewGeometry"), "Normal"))[2]
    moss = g.math("MULTIPLY", g.out(g.node("ShaderNodeMapRange", Value=up, From__Min=0.6,
                                           From__Max=0.95)),
                  g.out(g.node("ShaderNodeMapRange", Value=g.out(noise, "Factor"),
                               From__Min=0.45, From__Max=0.6)))
    color = g.mix_color(g.math("MULTIPLY", moss, 0.7), color, (0.08, 0.16, 0.04, 1.0))
    nd.principled(g, color, roughness=0.85,
                  normal=nd.bump(g, g.out(noise, "Factor"), strength=0.4, distance=0.03))


def build_blade(mat) -> None:
    """``BLADE``: grass blades, dark at the root and light at the tip; a shade per tuft."""
    g = nd.Graph(mat.node_tree)
    height = g.split(_coords(g, "Generated"))[2]
    random = g.out(g.node("ShaderNodeObjectInfo"), "Random")
    root = g.ramp(random, [(0.0, GRASS_DARK), (1.0, GRASS_MID)])
    tip = g.ramp(random, [(0.0, GRASS_MID), (0.75, GRASS_LIGHT), (1.0, GRASS_DRY)])
    color = g.mix_color(height, root, tip)
    nd.principled(g, color, roughness=0.75)


def build_flower(mat) -> None:
    """``FLOWER``: pastel heads (a colour per flower) on green stems."""
    g = nd.Graph(mat.node_tree)
    random = g.out(g.node("ShaderNodeObjectInfo"), "Random")
    head = g.ramp(random, [(0.0, (0.95, 0.95, 0.90, 1.0)), (0.3, (0.95, 0.80, 0.20, 1.0)),
                           (0.55, (0.90, 0.45, 0.60, 1.0)), (0.8, (0.55, 0.45, 0.90, 1.0)),
                           (1.0, (0.95, 0.95, 0.90, 1.0))])
    head.node.color_ramp.interpolation = "CONSTANT"
    is_head = _attr(g, "aig_head")
    color = g.mix_color(is_head, (0.06, 0.15, 0.03, 1.0), head)
    nd.principled(g, color, roughness=0.6)


def build_mushroom(mat) -> None:
    """``MUSHROOM``: red caps with pale spots, cream stems."""
    g = nd.Graph(mat.node_tree)
    cap = _attr(g, "aig_head")
    spots = g.node("ShaderNodeTexVoronoi", Vector=_coords(g), Scale=28.0)
    dot = g.out(g.node("ShaderNodeMapRange", Value=g.out(spots, "Distance"), From__Min=0.22,
                       From__Max=0.18))
    top = g.mix_color(dot, (0.55, 0.05, 0.03, 1.0), (0.92, 0.88, 0.78, 1.0))
    color = g.mix_color(cap, (0.85, 0.80, 0.68, 1.0), top)
    nd.principled(g, color, roughness=0.5)
