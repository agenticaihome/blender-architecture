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
"""

from __future__ import annotations

from typing import Dict, Iterable, List, Optional, Sequence

import bpy
from mathutils import Vector

from ..geometry import common
from ..materials import nodes as nd
from . import timeline as tl

GROUP = "AIG_Build"
MODIFIER = "AIG_Build"
SCENE_KEY = "aig_animation"

#: how far (m) a piece may appear after the plane passes it: stones, tiles
STONE_JITTER = 0.18
TILE_JITTER = 0.12
#: the stones follow the wall core, the tiles the roof boards, by this much (m)
STONE_LAG = 0.25
TILE_LAG = 0.35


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


def key(obj, name: str, frames_values: Iterable, interpolation: Optional[str] = None) -> None:
    """Keyframe the ``name`` input of ``obj``'s ``AIG_Build`` at ``(frame, value)`` pairs."""
    mod = obj.modifiers[MODIFIER]
    ident = next(item.identifier for item in mod.node_group.interface.items_tree
                 if getattr(item, "in_out", None) == "INPUT" and item.name == name)
    path = f'modifiers["{MODIFIER}"]["{ident}"]'
    for frame, value in frames_values:
        mod[ident] = float(value)
        obj.keyframe_insert(data_path=path, frame=float(frame))
    action = obj.animation_data.action if obj.animation_data else None
    if action is not None and not action.name.startswith("AIG_"):
        action.name = f"AIG_anim_{obj.name}"
    if interpolation:
        for fcurve in _fcurves(obj):
            if fcurve.data_path == path:
                for point in fcurve.keyframe_points:
                    point.interpolation = interpolation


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
    if not objects:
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
    for objects in found.values():
        objects.sort(key=lambda o: o.name)
    return found


def clear_animation(scene: Optional["bpy.types.Scene"] = None) -> int:
    """Remove the build modifiers and keyframes; the house is static again."""
    scene = scene or bpy.context.scene
    cleared = 0
    coll = bpy.data.collections.get(common.HOUSE_COLLECTION)
    for obj in (coll.all_objects if coll is not None else []):
        mod = obj.modifiers.get(MODIFIER)
        if mod is not None:
            obj.modifiers.remove(mod)
            cleared += 1
        if obj.animation_data is not None:
            obj.animation_data_clear()
    for action in list(bpy.data.actions):
        if action.name.startswith("AIG_") and action.users == 0:
            bpy.data.actions.remove(action)
    if SCENE_KEY in scene:
        del scene[SCENE_KEY]
    return cleared


def animate_house(house, scene: Optional["bpy.types.Scene"] = None,
                  timing: Optional[tl.Timing] = None) -> Dict[str, object]:
    """Keyframe the construction of the generated ``house``; the scene ends on the static house.

    Returns ``events`` (with their frames), ``frame_start``/``frame_end`` and ``fps``.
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
    scene.render.fps = fps
    scene.render.fps_base = 1.0
    scene.frame_start, scene.frame_end = start, end
    scene[SCENE_KEY] = json.dumps({"timing": timing.to_dict(), "frames": [start, end]})
    scene.frame_set(end)  # the saved .blend and the glTF show the finished house
    return {"events": done, "frame_start": start, "frame_end": end, "fps": fps}
