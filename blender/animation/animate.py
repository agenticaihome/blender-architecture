"""Keyframes for the construction events of :mod:`.timeline` (README section 16).

Nothing is animated by hand: every generated object gets one shared Geometry
Nodes modifier, ``AIG_Build``, as its last modifier, and an event only keyframes
its inputs:

* ``Build`` 0 -> 1 sweeps a plane along ``Direction`` (in the object's space):
  everything beyond the plane is gone, and each piece (a stone, a tile: a mesh
  island) appears whole when the plane reaches its lowest point, plus a random
  ``Jitter`` (stones are not laid in a perfect line) and a ``Lag`` for the pieces
  of the second material (the stones after the wall core, the tiles after the
  roof boards). What the plane cuts through is squashed onto it, so a plaster
  wall *rises* with its window holes, a gable grows as a trapezoid and a roof is
  boarded and tiled from the eaves up to the ridge.
* ``Scale`` 0 -> 1 grows a piece from ``Centre`` (shared by every part of a
  window or door, so it pops in as one thing).

``Build`` 1 and ``Scale`` 1 leave the geometry exactly as generated, so the last
frame is the static house. :func:`animate_house` first removes every previous
modifier and keyframe: calling it again gives the same animation, and
``generate_house`` (which recreates the objects) leaves none behind.

The environment and the light only get keyframes on inputs that already exist,
with the static value at the end of the day:

* ``GROW_GRASS``: the terrain's ``aig_bare`` (trodden earth of the building site,
  read by the ground material) 1 -> 0 and the ``Grow`` of its ``AIG_Grass``;
* ``GROW_TREE`` / ``ADD_DECORATION``: ``Grow`` / ``Decorate`` of ``AIG_Props``
  (trees and bushes; path stones and mushrooms; the rocks are always there);
* ``SUNSET``: the sun goes down and warms, the sky (``AIG_SkyTint``, ``AIG_Sky``)
  darkens to dusk, the exposure opens a little;
* ``LIGHT_WINDOW``: the window's glass ``aig_light`` 0 -> 1 (its emission).

The camera orbits the house slowly during the whole animation (:func:`orbit`,
``Timing.orbit`` degrees per second) and stops on the view of the static render.
"""

from __future__ import annotations

from typing import Dict, Iterable, List, Optional, Sequence

import bpy
from mathutils import Vector

from ..environment import lighting
from ..geometry import common
from ..materials import nodes as nd
from . import timeline as tl

GROUP = "AIG_Build"
MODIFIER = "AIG_Build"
SCENE_KEY = "aig_animation"
#: empty at the centre of the house that carries the camera round (see orbit)
PIVOT = "AIG_CameraOrbit"

#: how far (m) a piece may appear after the plane passes it: stones, tiles
STONE_JITTER = 0.18
TILE_JITTER = 0.12
#: the stones follow the wall core, the tiles the roof boards, by this much (m)
STONE_LAG = 0.25
TILE_LAG = 0.35

#: the evening (SUNSET): the sun low and orange, the sky at dusk, a slightly longer exposure
DUSK_SUN = (9.0, -150.0)  # elevation, azimuth (degrees), as lighting.SUN_DIRECTION
DUSK_SUN_ENERGY = 2.4
DUSK_SUN_COLOR = (1.0, 0.48, 0.2)
DUSK_SKY_TINT = (0.62, 0.52, 0.78, 1.0)
DUSK_SKY_STRENGTH = 0.5
DUSK_EXPOSURE = 0.5


def build_group() -> "bpy.types.GeometryNodeTree":
    """The shared ``AIG_Build`` node group (made once per file)."""
    existing = bpy.data.node_groups.get(GROUP)
    if existing is not None:
        return existing
    tree = nd.new_geometry_group(GROUP)
    nd.add_input(tree, "Build", "NodeSocketFloat", 1.0, 0.0, 1.0)
    nd.add_input(tree, "Direction", "NodeSocketVector", (0.0, 0.0, 1.0))
    nd.add_input(tree, "Low", "NodeSocketFloat", -1.0)
    nd.add_input(tree, "High", "NodeSocketFloat", 1.0)
    nd.add_input(tree, "Jitter", "NodeSocketFloat", 0.0, 0.0)
    nd.add_input(tree, "Lag", "NodeSocketFloat", 0.0, 0.0)
    nd.add_input(tree, "Seed", "NodeSocketInt", 0)
    nd.add_input(tree, "Centre", "NodeSocketVector", (0.0, 0.0, 0.0))
    nd.add_input(tree, "Scale", "NodeSocketFloat", 1.0, 0.0)

    g = nd.Graph(tree)
    inp = g.node("NodeGroupInput")
    out = g.node("NodeGroupOutput")
    get = lambda name: g.out(inp, name)  # noqa: E731
    direction = get("Direction")
    position = g.out(g.node("GeometryNodeInputPosition"))
    along = g.vmath("DOT_PRODUCT", position, direction)

    # the plane: Low (nothing) -> beyond the last piece's key (everything)
    reach = g.math("SUBTRACT", g.math("ADD", g.math("ADD", get("High"), get("Jitter")), get("Lag")),
                   get("Low"))
    plane = g.math("MULTIPLY_ADD", get("Build"), reach, get("Low"))

    # key of a piece: its lowest point, + jitter, + lag for the second material
    island = g.out(g.node("GeometryNodeInputMeshIsland"), "Island Index")
    lowest = g.out(g.node("GeometryNodeFieldMinAndMax", {"data_type": "FLOAT", "domain": "POINT"},
                          Value=along, Group__ID=island), "Min")
    jitter = g.math("MULTIPLY", g.random("FLOAT", 0.0, 1.0, get("Seed"), island), get("Jitter"))
    material = g.out(g.node("GeometryNodeInputMaterialIndex"))
    second = g.math("MULTIPLY", g.math("GREATER_THAN", material, 0.5), get("Lag"))
    material_key = g.out(g.node("GeometryNodeFieldMinAndMax", {"data_type": "FLOAT", "domain": "POINT"},
                                Value=second, Group__ID=island), "Max")
    key = g.math("ADD", g.math("ADD", lowest, jitter), material_key)
    gone = g.math("MAXIMUM", g.math("GREATER_THAN", key, plane),
                  g.math("LESS_THAN", get("Scale"), 0.001))
    geo = g.node("GeometryNodeDeleteGeometry", {"domain": "POINT"}, Geometry=get("Geometry"),
                 Selection=g.math("GREATER_THAN", gone, 0.5))

    # what the plane cuts through is pushed back onto it
    beyond = g.math("MAXIMUM", g.math("SUBTRACT", along, plane), 0.0)
    geo = g.node("GeometryNodeSetPosition", Geometry=g.out(geo),
                 Offset=g.vmath("SCALE", direction, scale=g.math("MULTIPLY", beyond, -1.0)))

    # and the whole piece grows from Centre
    centre = get("Centre")
    grown = g.vmath("ADD", centre, g.vmath("SCALE", g.vmath("SUBTRACT", position, centre),
                                           scale=get("Scale")))
    geo = g.node("GeometryNodeSetPosition", Geometry=g.out(geo), Position=grown)
    g.links.new(g.out(geo), out.inputs[0])
    return tree


# ---------------------------------------------------------------------------
# one object
# ---------------------------------------------------------------------------


def _local_direction(obj, world: Sequence[float]) -> Vector:
    local = obj.matrix_world.to_3x3().inverted() @ Vector(world)
    return local.normalized() if local.length > 1e-9 else Vector((0.0, 0.0, 1.0))


def _evaluated_coords(obj) -> List[Vector]:
    depsgraph = bpy.context.evaluated_depsgraph_get()
    evaluated = obj.evaluated_get(depsgraph)
    mesh = evaluated.to_mesh()
    try:
        return [v.co.copy() for v in mesh.vertices]
    finally:
        evaluated.to_mesh_clear()


def add_build(obj, direction=(0.0, 0.0, 1.0), jitter: float = 0.0, lag: float = 0.0,
              seed: int = 0) -> "bpy.types.Modifier":
    """Put (or reset) the ``AIG_Build`` modifier on ``obj``; ``direction`` is in world space."""
    old = obj.modifiers.get(MODIFIER)
    if old is not None:
        obj.modifiers.remove(old)
    local = _local_direction(obj, direction)
    coords = _evaluated_coords(obj)  # with the stones and tiles of the other modifiers
    along = [c.dot(local) for c in coords] or [0.0]
    mod = obj.modifiers.new(MODIFIER, "NODES")
    mod.node_group = build_group()
    for name, value in (("Direction", tuple(local)), ("Low", min(along) - 1e-3),
                        ("High", max(along) + 1e-3), ("Jitter", float(jitter)),
                        ("Lag", float(lag)), ("Seed", int(seed))):
        nd.set_modifier_input(mod, name, value)
    # the pieces of a window grow from the opening's centre (set by set_centre)
    nd.set_modifier_input(mod, "Centre", tuple(sum(coords, Vector()) / max(1, len(coords))))
    return mod


def set_centre(obj, world_centre: Sequence[float]) -> None:
    mod = obj.modifiers[MODIFIER]
    nd.set_modifier_input(mod, "Centre", tuple(obj.matrix_world.inverted() @ Vector(world_centre)))


def key(obj, name: str, frames_values: Iterable, interpolation: Optional[str] = None,
        modifier: str = MODIFIER) -> None:
    """Keyframe the ``name`` input of ``obj``'s modifier at ``(frame, value)`` pairs."""
    mod = obj.modifiers[modifier]
    ident = next(item.identifier for item in mod.node_group.interface.items_tree
                 if getattr(item, "in_out", None) == "INPUT" and item.name == name)
    path = f'modifiers["{modifier}"]["{ident}"]'
    for frame, value in frames_values:
        mod[ident] = float(value)
        obj.keyframe_insert(data_path=path, frame=float(frame))
    _own(obj)
    if interpolation:
        for fcurve in _fcurves(obj):
            if fcurve.data_path == path:
                for point in fcurve.keyframe_points:
                    point.interpolation = interpolation


def _own(idblock) -> None:
    """Name the action of ``idblock`` AIG_anim_<name>, so clear_animation finds it."""
    action = idblock.animation_data.action if idblock.animation_data else None
    if action is not None and not action.name.startswith("AIG_"):
        action.name = f"AIG_anim_{idblock.name}"


def key_property(owner, prop: str, frames_values: Iterable) -> None:
    """Keyframe a custom property (``obj["aig_light"]``) or an RNA property of ``owner``."""
    custom = prop.startswith("aig_")
    path = f'["{prop}"]' if custom else prop
    for frame, value in frames_values:
        if custom:
            owner[prop] = value
        else:
            setattr(owner, prop, value)
        owner.keyframe_insert(data_path=path, frame=float(frame))
    if custom and hasattr(owner, "update_tag"):
        # a new custom property does not reach the evaluated copy (where the keys are
        # evaluated and Cycles reads it) until the owner is tagged
        owner.update_tag()


def _fcurves(obj):
    anim = obj.animation_data
    action = anim.action if anim else None
    if action is None:
        return []
    if hasattr(action, "fcurves"):  # Blender <= 4.3
        return list(action.fcurves)
    curves = []  # slotted actions (4.4+): layers -> strips -> channelbags
    for layer in action.layers:
        for strip in layer.strips:
            for bag in strip.channelbags:
                curves.extend(bag.fcurves)
    return curves


# ---------------------------------------------------------------------------
# events (README 16: animate(event="BUILD_WALL", object=wall, duration=1.5))
# ---------------------------------------------------------------------------


def _bounds_centre(objects) -> Vector:
    lo, hi, centre = common.frame_scene(objects)
    return centre


def _slope_direction(obj) -> Vector:
    """Up the roof slab, in world space: the steepest ascent along its biggest face."""
    mesh = obj.data
    if not mesh.polygons:
        return Vector((0.0, 0.0, 1.0))
    face = max(mesh.polygons, key=lambda p: p.area)
    normal = (obj.matrix_world.to_3x3() @ face.normal).normalized()
    up = Vector((0.0, 0.0, 1.0))
    slope = up - normal * up.dot(normal)
    return slope.normalized() if slope.length > 1e-6 else up


def animate(event: str, objects: List["bpy.types.Object"], first: int, last: int,
            seed: int = 0, part: Optional[str] = None) -> None:
    """Keyframe one event of :mod:`.timeline` on its objects, between two frames."""
    if event == "SUNSET":
        sunset(first, last)
        return
    if not objects:
        return
    if event in ("GROW_GRASS", "GROW_TREE", "ADD_DECORATION"):
        grow(event, objects[0], first, last)
        return
    if event == "LIGHT_WINDOW":
        for obj in objects:
            if obj.get("aig_type") == "window_glass":
                key_property(obj, "aig_light", ((first, 0.0), (last, 1.0)))
                _own(obj)
        return
    if event in ("ADD_WINDOW", "ADD_DOOR"):
        centre = _bounds_centre(objects)
        pop = first + 0.7 * (last - first)
        for obj in objects:
            add_build(obj, seed=seed)
            set_centre(obj, centre)
            key(obj, "Scale", ((first, 0.0), (pop, 1.08), (last, 1.0)))
        return
    for i, obj in enumerate(objects):
        kind = obj.get("aig_type", "")
        direction, jitter, lag = (0.0, 0.0, 1.0), 0.0, 0.0
        if event == "BUILD_FOUNDATION":
            direction = (1.0, 0.35, 0.0)  # laid across the plot
        elif event == "BUILD_WALL":
            if obj.modifiers.get("AIG_Stone") is not None:
                jitter, lag = STONE_JITTER, STONE_LAG
        elif kind == "roof_slab":
            direction, jitter, lag = tuple(_slope_direction(obj)), TILE_JITTER, TILE_LAG
        elif kind == "roof_ridge":
            dims = obj.dimensions
            direction = (1.0, 0.0, 0.0) if dims.x >= dims.y else (0.0, 1.0, 0.0)
        add_build(obj, direction, jitter=jitter, lag=lag, seed=seed + i)
        key(obj, "Build", ((first, 0.0), (last, 1.0)), "LINEAR" if kind == "roof_slab" else None)


def grow(event: str, obj, first: int, last: int) -> None:
    """The garden: bare earth -> grass, trees and bushes, then the decoration."""
    if event == "GROW_GRASS":
        key_property(obj, "aig_bare", ((first, 1.0), (last, 0.0)))
        if obj.modifiers.get("AIG_Grass") is not None:
            key(obj, "Grow", ((first, 0.0), (last, 1.0)), modifier="AIG_Grass")
        _own(obj)
    else:
        name = "Grow" if event == "GROW_TREE" else "Decorate"
        key(obj, name, ((first, 0.0), (last, 1.0)), modifier="AIG_Props")


def _sun_rotation(sun, elevation: float, azimuth: float):
    import math

    e, a = math.radians(elevation), math.radians(azimuth)
    towards = Vector((math.cos(e) * math.cos(a), math.cos(e) * math.sin(a), math.sin(e)))
    return towards.to_track_quat("Z", "Y").to_euler("XYZ", sun.rotation_euler)


def sunset(first: int, last: int, scene: Optional["bpy.types.Scene"] = None) -> None:
    """The sun goes down, the sky turns to dusk; first = the day of the static scene."""
    scene = scene or bpy.context.scene
    sun = bpy.data.objects.get("AIG_Sun")
    if sun is not None:
        day = sun.rotation_euler.copy()
        key_property(sun, "rotation_euler", ((first, day), (last, _sun_rotation(sun, *DUSK_SUN))))
        _own(sun)
        light = sun.data
        key_property(light, "energy", ((first, light.energy), (last, DUSK_SUN_ENERGY)))
        key_property(light, "color", ((first, tuple(light.color)), (last, DUSK_SUN_COLOR)))
        _own(light)
    world = scene.world
    tree = world.node_tree if world is not None and world.use_nodes else None
    tint = tree.nodes.get(lighting.SKY_TINT) if tree is not None else None
    sky = tree.nodes.get(lighting.SKY_NODE) if tree is not None else None
    if tint is not None and sky is not None:
        colour = nd.socket(tint.inputs, "B", "color")
        strength = sky.inputs["Strength"]
        for socket, values in ((colour, ((first, tuple(colour.default_value)), (last, DUSK_SKY_TINT))),
                               (strength, ((first, strength.default_value), (last, DUSK_SKY_STRENGTH)))):
            for frame, value in values:
                socket.default_value = value
                socket.keyframe_insert("default_value", frame=float(frame))
        _own(tree)
    view = scene.view_settings
    key_property(view, "exposure", ((first, view.exposure), (last, view.exposure + DUSK_EXPOSURE)))
    _own(scene)


def orbit(first: int, last: int, degrees: float,
          scene: Optional["bpy.types.Scene"] = None) -> Optional["bpy.types.Object"]:
    """The camera turns ``degrees`` round the house at a constant speed and ends on its pose.

    The camera of the static render (generator.setup_camera_and_light) is parented to
    an empty at the centre of the house that turns about Z with linear keys from
    ``-degrees`` to 0: same distance and height all along (the whole house stays in
    the frame), counter-clockwise, and the last frame is the static render.
    """
    import math

    scene = scene or bpy.context.scene
    cam = scene.camera
    if cam is None or degrees <= 0.0 or "aig_centre" not in cam:
        return None
    pivot = bpy.data.objects.new(PIVOT, None)
    for coll in cam.users_collection:
        coll.objects.link(pivot)
    pivot.location = Vector(cam["aig_centre"])
    pivot.empty_display_size = 0.5
    pivot["aig_type"] = "camera_orbit"  # not exported to the glTF (prepared_for_gltf)
    bpy.context.view_layer.update()
    world = cam.matrix_world.copy()
    cam.parent = pivot
    cam.matrix_parent_inverse = pivot.matrix_world.inverted()
    cam.matrix_world = world
    for frame, angle in ((first, -math.radians(degrees)), (last, 0.0)):
        pivot.rotation_euler = (0.0, 0.0, angle)
        pivot.keyframe_insert(data_path="rotation_euler", index=2, frame=float(frame))
    for fcurve in _fcurves(pivot):
        for point in fcurve.keyframe_points:
            point.interpolation = "LINEAR"
    _own(pivot)
    return pivot


def _remove_orbit() -> None:
    """Back to the static camera: unparent it on its last (static) pose, drop the pivot."""
    pivot = bpy.data.objects.get(PIVOT)
    if pivot is None:
        return
    pivot.animation_data_clear()
    pivot.rotation_euler = (0.0, 0.0, 0.0)
    bpy.context.view_layer.update()
    for child in list(pivot.children):
        world = child.matrix_world.copy()
        child.parent = None
        child.matrix_parent_inverse.identity()
        child.matrix_world = world
    bpy.data.objects.remove(pivot)


# ---------------------------------------------------------------------------
# the whole house
# ---------------------------------------------------------------------------


def targets(scene: Optional["bpy.types.Scene"] = None) -> Dict[str, List["bpy.types.Object"]]:
    """Generated objects by their ``aig_target`` tag (see generator.tag_targets)."""
    coll = bpy.data.collections.get(common.HOUSE_COLLECTION)
    found: Dict[str, List["bpy.types.Object"]] = {}
    if coll is None:
        return found
    for obj in coll.all_objects:
        target = obj.get("aig_target")
        if target:
            found.setdefault(target, []).append(obj)
    for obj in coll.all_objects:
        kind = obj.get("aig_type")
        if kind == "terrain":
            found.setdefault(tl.GRASS_TARGET, []).append(obj)
        elif kind == "vegetation":
            found.setdefault(tl.TREES_TARGET, []).append(obj)
            found.setdefault(tl.DECORATION_TARGET, []).append(obj)
        elif obj.type == "LIGHT" and obj.name == "AIG_Sun":
            found.setdefault(tl.SKY_TARGET, []).append(obj)
    for objects in found.values():
        objects.sort(key=lambda o: o.name)
    return found


def clear_animation(scene: Optional["bpy.types.Scene"] = None) -> int:
    """Remove the build modifiers and keyframes; the house is static again."""
    scene = scene or bpy.context.scene
    cleared = 0
    if SCENE_KEY in scene:
        scene.frame_set(scene.frame_start)  # the day: the sun and the sky keep their first keys
    _remove_orbit()
    coll = bpy.data.collections.get(common.HOUSE_COLLECTION)
    for obj in (coll.all_objects if coll is not None else []):
        mod = obj.modifiers.get(MODIFIER)
        if mod is not None:
            obj.modifiers.remove(mod)
            cleared += 1
        if obj.animation_data is not None:
            obj.animation_data_clear()
        for prop in ("aig_light", "aig_bare"):
            if prop in obj:
                del obj[prop]
        for name, inputs in (("AIG_Grass", ("Grow",)), ("AIG_Props", ("Grow", "Decorate"))):
            mod = obj.modifiers.get(name)
            if mod is not None:
                for item in inputs:
                    nd.set_modifier_input(mod, item, 1.0)
        if obj.type == "LIGHT" and obj.data.animation_data is not None:
            obj.data.animation_data_clear()
    world = scene.world
    if world is not None and world.node_tree is not None and world.node_tree.animation_data:
        world.node_tree.animation_data_clear()
    if scene.animation_data is not None and scene.animation_data.action is not None \
            and scene.animation_data.action.name.startswith("AIG_"):
        scene.animation_data_clear()
    for action in list(bpy.data.actions):
        if action.name.startswith("AIG_") and action.users == 0:
            bpy.data.actions.remove(action)
    if SCENE_KEY in scene:
        del scene[SCENE_KEY]
    return cleared


def animate_house(house, scene: Optional["bpy.types.Scene"] = None,
                  timing: Optional[tl.Timing] = None) -> Dict[str, object]:
    """Keyframe the construction of the generated ``house``; the scene ends on the static house.

    Returns ``events`` (with their frames), ``frame_start``/``frame_end``, ``fps`` and
    ``orbit_degrees`` (how far the camera turns, see :func:`orbit`).
    """
    import json

    scene = scene or bpy.context.scene
    timing = timing or tl.Timing()
    clear_animation(scene)
    events = tl.plan(house, timing)
    fps = int(timing.fps)
    found = targets(scene)
    done = []
    for event, first, last in tl.to_frames(events, fps):
        objects = found.get(event.target, [])
        animate(event.kind, objects, first, last, seed=int(house.seed),
                part=event.detail.get("part"))
        done.append({"kind": event.kind, "target": event.target, "first": first, "last": last,
                     "objects": len(objects)})
    start, end = tl.frame_range(events, timing)
    day = tl.frame_of(tl.day_end(events), fps)
    degrees = tl.orbit_degrees(start, end, timing)
    if orbit(start, end, degrees, scene) is None:
        degrees = 0.0
    scene.render.fps = fps
    scene.render.fps_base = 1.0
    scene.frame_start, scene.frame_end = start, end
    scene[SCENE_KEY] = json.dumps({"timing": timing.to_dict(), "frames": [start, end],
                                   "day_end": min(day, end)})
    bpy.context.view_layer.update()
    scene.frame_set(end)  # the saved .blend and the glTF show the finished house
    return {"events": done, "frame_start": start, "frame_end": end, "fps": fps,
            "frame_day_end": min(day, end), "orbit_degrees": round(degrees, 2)}
