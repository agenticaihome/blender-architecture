"""Lighting (README section 25, Milestone 2): a warm sun, a soft sky, a diorama look.

* the sky: a gradient from a pale horizon to a blue zenith (the same horizon
  colour the ground fades to, see :mod:`blender.materials.nature`), which also
  lights the scene softly from every side;
* the sun: warm, low enough for long soft shadows, from behind the camera's
  left so the two walls in view are lit differently;
* colour management: AgX with a bit more contrast, and Cycles settings that keep
  the CPU render fast (few bounces, adaptive sampling, denoising).

Everything is (re)created by name, so calling it again changes nothing.
"""

from __future__ import annotations

import math
from typing import Optional

import bpy
from mathutils import Euler, Vector

from ..materials import nature
from ..materials import nodes as nd

SUN_ENERGY = 4.2
SUN_COLOR = (1.0, 0.93, 0.82)
#: (elevation, azimuth) of the light, in degrees; azimuth from +X, counter-clockwise.
SUN_DIRECTION = (40.0, -160.0)
SKY_STRENGTH = 0.9
#: node names of the world, for the evening of the construction animation
SKY_TINT = "AIG_SkyTint"
SKY_NODE = "AIG_Sky"


def setup_world(scene) -> "bpy.types.World":
    world = bpy.data.worlds.get("AIG_World") or bpy.data.worlds.new("AIG_World")
    scene.world = world
    world.use_nodes = True
    tree = world.node_tree
    tree.nodes.clear()
    g = nd.Graph(tree)
    direction = g.out(g.node("ShaderNodeTexCoord"), "Generated")
    up = g.split(g.vmath("NORMALIZE", direction))[2]
    t = g.out(g.node("ShaderNodeMapRange", Value=up, From__Min=-0.02, From__Max=0.55))
    sky = g.ramp(t, [(0.0, nature.HORIZON), (0.35, (0.42, 0.58, 0.78, 1.0)), (1.0, nature.ZENITH)])
    # white: the day; the construction animation turns it to dusk (SUNSET)
    tint = g.node("ShaderNodeMix", {"data_type": "RGBA", "blend_type": "MULTIPLY"})
    tint.name = SKY_TINT
    g.set(tint, "Factor", 1.0, "float")
    g.set(tint, "A", sky, "color")
    g.set(tint, "B", (1.0, 1.0, 1.0, 1.0), "color")
    background = g.node("ShaderNodeBackground", Color=g.out(tint, "Result", "color"),
                        Strength=SKY_STRENGTH)
    background.name = SKY_NODE
    output = g.node("ShaderNodeOutputWorld")
    g.links.new(background.outputs[0], output.inputs["Surface"])
    # a smooth gradient needs no importance map: building one cost ~2 s per render
    settings = getattr(world, "cycles", None)
    if settings is not None and hasattr(settings, "sampling_method"):
        settings.sampling_method = "NONE"
    return world


def setup_sun(scene, centre: Vector, radius: float, coll) -> "bpy.types.Object":
    data = bpy.data.lights.get("AIG_Sun") or bpy.data.lights.new("AIG_Sun", type="SUN")
    data.energy = SUN_ENERGY
    data.color = SUN_COLOR
    if hasattr(data, "angle"):
        data.angle = math.radians(4.0)  # soft shadows
    sun = bpy.data.objects.get("AIG_Sun")
    if sun is None:
        sun = bpy.data.objects.new("AIG_Sun", data)
    if sun.name not in coll.objects:
        for owner in list(sun.users_collection):
            owner.objects.unlink(sun)
        coll.objects.link(sun)
    elevation, azimuth = (math.radians(v) for v in SUN_DIRECTION)
    towards = Vector((math.cos(elevation) * math.cos(azimuth),
                      math.cos(elevation) * math.sin(azimuth), math.sin(elevation)))
    sun.location = centre + towards * radius * 2.0
    # a sun shines along its local -Z
    sun.rotation_euler = towards.to_track_quat("Z", "Y").to_euler()
    return sun


def setup_render(scene) -> None:
    """Colour management and the Cycles settings of a fast, clean CPU render."""
    view = scene.view_settings
    for transform in ("AgX", "Filmic"):
        try:
            view.view_transform = transform
            break
        except TypeError:
            continue
    for look in ("AgX - Medium High Contrast", "AgX - Base Contrast", "None"):
        try:
            view.look = look
            break
        except TypeError:
            continue
    view.exposure = 0.0
    cycles = getattr(scene, "cycles", None)
    if cycles is None:
        return
    for name, value in (("max_bounces", 6), ("diffuse_bounces", 2), ("glossy_bounces", 2),
                        ("transmission_bounces", 4), ("transparent_max_bounces", 6),
                        ("volume_bounces", 0), ("caustics_reflective", False),
                        ("caustics_refractive", False), ("blur_glossy", 1.0),
                        ("sample_clamp_indirect", 6.0), ("use_adaptive_sampling", True),
                        ("adaptive_threshold", 0.04), ("use_denoising", True)):
        if hasattr(cycles, name):
            setattr(cycles, name, value)


def setup_lighting(scene, centre: Vector, radius: float, coll) -> "bpy.types.Object":
    setup_world(scene)
    setup_render(scene)
    return setup_sun(scene, centre, radius, coll)
