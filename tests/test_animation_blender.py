"""Construction animation tests (README section 16). They MUST run inside Blender:

    blender --background --python tests/run_in_blender.py

Plain functions, collected by the runner like ``test_geometry.py``.
"""

from __future__ import annotations

import os
import sys
import tempfile

import bpy
from mathutils import Vector

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if REPO not in sys.path:
    sys.path.insert(0, REPO)

from blender.animation import animate, timeline  # noqa: E402
from blender.environment import lighting  # noqa: E402
from blender.geometry import common, generator  # noqa: E402
from blender.model import House  # noqa: E402

EXAMPLES = os.path.join(REPO, "examples")
HOUSE_KINDS = ("Walls", "Floors", "Roof", "Openings")
BUILD = ("BUILD_FOUNDATION", "BUILD_WALL", "ADD_WINDOW", "ADD_DOOR", "BUILD_ROOF")


def _fresh(name="cottage", stone=False, environment=False):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    house = House.load(os.path.join(EXAMPLES, name + ".json"))
    house.stone_walls = stone
    generator.generate_house(house, environment=environment)
    return house


def _house_objects():
    objects = []
    for kind in HOUSE_KINDS:
        coll = bpy.data.collections.get(f"AIG_{kind}")
        if coll is not None:
            objects.extend(coll.objects)
    return sorted(objects, key=lambda o: o.name)


def _evaluated(objects):
    """name -> (vertex count, rounded world bounds) of the evaluated meshes."""
    depsgraph = bpy.context.evaluated_depsgraph_get()
    out = {}
    for obj in objects:
        ev = obj.evaluated_get(depsgraph)
        mesh = ev.to_mesh()
        coords = [obj.matrix_world @ v.co for v in mesh.vertices]
        bounds = None
        if coords:
            bounds = tuple(round(f(c[i] for c in coords), 3) for f in (min, max) for i in range(3))
        out[obj.name] = (len(mesh.vertices), bounds)
        ev.to_mesh_clear()
    return out


def test_every_house_object_is_tagged_with_a_timeline_target():
    house = _fresh("medieval_house")
    planned = {e.target for e in timeline.plan(house)}
    found = animate.targets()
    for obj in _house_objects():
        assert obj.get("aig_target") in planned, (obj.name, obj.get("aig_target"))
    house_targets = {t for t in planned if not t.startswith(("env:", "sky"))}
    assert set(found) == house_targets  # and every event of the house has its objects


def test_keyframes_exist_for_every_element():
    _fresh("cottage", stone=True)
    result = animate.animate_house(generator.load_model(), timing=timeline.Timing(fps=12))
    assert all(e["objects"] > 0 for e in result["events"] if e["kind"] in BUILD), result["events"]
    for obj in _house_objects():
        mod = obj.modifiers.get(animate.MODIFIER)
        assert mod is not None and obj.modifiers[-1] == mod, obj.name  # the last modifier
        curves = animate._fcurves(obj)
        assert curves and all(len(c.keyframe_points) >= 2 for c in curves), obj.name
    scene = bpy.context.scene
    assert (scene.frame_start, scene.frame_end) == (result["frame_start"], result["frame_end"])
    assert scene.render.fps == 12 and scene.frame_current == scene.frame_end


def _grass_count():
    terrain = bpy.data.objects["AIG_terrain"]
    depsgraph = bpy.context.evaluated_depsgraph_get()
    return sum(1 for inst in depsgraph.object_instances
               if inst.is_instance and inst.parent and inst.parent.original == terrain)


def test_first_frame_is_the_empty_site_and_last_frame_the_static_house():
    house = _fresh("cottage", stone=True, environment=True)
    garden = bpy.data.objects["AIG_vegetation"]
    static = _evaluated(_house_objects() + [garden])
    grass = _grass_count()
    result = animate.animate_house(house)
    scene = bpy.context.scene
    scene.frame_set(1)
    empty = _evaluated(_house_objects())
    assert all(count == 0 for count, _ in empty.values()), \
        [n for n, (c, _) in empty.items() if c][:5]
    # a building site: the terrain, its rocks and the woods; no grass, no garden trees yet
    assert bpy.data.objects["AIG_terrain"].data.vertices and _grass_count() == 0
    assert 0 < _evaluated([garden])[garden.name][0] < static[garden.name][0]
    assert bpy.data.objects["AIG_terrain"]["aig_bare"] == 1.0
    assert bpy.data.objects["AIG_forest"].modifiers["AIG_Props"]  # the woods are not animated
    scene.frame_set(result["frame_end"])
    assert _evaluated(_house_objects() + [garden]) == static
    assert _grass_count() == grass > 1000


def test_walls_rise_course_by_course_and_windows_come_after():
    house = _fresh("cottage", stone=True)
    result = animate.animate_house(house, timing=timeline.Timing(fps=24))
    scene = bpy.context.scene
    walls = [e for e in result["events"] if e["kind"] == "BUILD_WALL"]
    wall = walls[0]
    obj = animate.targets()[wall["target"]][0]
    counts, tops = [], []
    for frame in range(wall["first"], wall["last"] + 1, 4):
        scene.frame_set(frame)
        count, bounds = _evaluated([obj])[obj.name]
        counts.append(count)
        tops.append(bounds[5] if bounds else None)
    assert counts == sorted(counts) and counts[0] < counts[-1]  # stones are only added
    heights = [t for t in tops if t is not None]
    assert heights == sorted(heights) and heights[0] < heights[-1]  # and the wall rises
    # mid-wall, no window of that storey is there yet
    scene.frame_set((wall["first"] + wall["last"]) // 2)
    windows = [o for e in result["events"] if e["kind"] == "ADD_WINDOW"
               for o in animate.targets()[e["target"]]]
    assert windows and all(c == 0 for c, _ in _evaluated(windows).values())


def test_roof_is_tiled_from_the_eaves_up():
    house = _fresh("small_house")
    result = animate.animate_house(house)
    scene = bpy.context.scene
    slab = next(e for e in result["events"] if e["target"] == timeline.roof_target("slab"))
    obj = animate.targets()[slab["target"]][0]
    scene.frame_set(slab["last"])
    full = _evaluated([obj])[obj.name][1]
    scene.frame_set((slab["first"] + slab["last"]) // 2)
    half = _evaluated([obj])[obj.name][1]
    assert half[2] == full[2]  # the eaves are there
    assert half[5] < full[5]   # the ridge is not yet


def test_sunset_and_the_windows_light_up_after_the_day():
    house = _fresh("cottage", environment=True)
    generator.setup_camera_and_light(house)
    scene = bpy.context.scene
    sun = bpy.data.objects["AIG_Sun"]
    sky = scene.world.node_tree.nodes[lighting.SKY_NODE]
    day = (round(sun.data.energy, 4), tuple(round(v, 4) for v in sun.rotation_euler),
           round(sky.inputs["Strength"].default_value, 4), round(scene.view_settings.exposure, 4))
    result = animate.animate_house(house)
    glass = [o for o in _house_objects() if o.get("aig_type") == "window_glass"]
    lights = [e for e in result["events"] if e["kind"] == "LIGHT_WINDOW"]
    assert glass and lights and all(e["objects"] for e in lights)

    def state():
        return (round(sun.data.energy, 4), tuple(round(v, 4) for v in sun.rotation_euler),
                round(sky.inputs["Strength"].default_value, 4),
                round(scene.view_settings.exposure, 4))

    scene.frame_set(result["frame_day_end"])  # the finished house in the static light
    assert state() == day and all(o["aig_light"] == 0.0 for o in glass)
    assert bpy.data.objects["AIG_terrain"]["aig_bare"] == 0.0
    scene.frame_set(result["frame_end"])  # the evening
    energy, rotation, strength, exposure = state()
    assert energy == animate.DUSK_SUN_ENERGY and strength == animate.DUSK_SKY_STRENGTH
    assert exposure == round(day[3] + animate.DUSK_EXPOSURE, 4) and rotation != day[1]
    assert all(o["aig_light"] == 1.0 for o in glass)
    # one window after another
    scene.frame_set(lights[0]["last"])
    assert sorted(o["aig_light"] for o in glass)[-1] == 1.0
    assert sorted(o["aig_light"] for o in glass)[0] == 0.0
    # clearing gives the day back
    animate.clear_animation(scene)
    assert state() == day and not any("aig_light" in o for o in glass)


def test_animate_again_and_regenerate_are_idempotent():
    house = _fresh("cottage")
    first = animate.animate_house(house)
    actions = sorted(a.name for a in bpy.data.actions)
    keyed = {o.name: [len(c.keyframe_points) for c in animate._fcurves(o)] for o in _house_objects()}
    again = animate.animate_house(house)
    assert again == first
    assert sorted(a.name for a in bpy.data.actions) == actions
    assert {o.name: [len(c.keyframe_points) for c in animate._fcurves(o)]
            for o in _house_objects()} == keyed
    assert all(sum(m.name == animate.MODIFIER for m in o.modifiers) == 1 for o in _house_objects())
    # a new house from the model: no modifier, no keyframe left behind, then the same animation
    generator.generate_house(house, environment=False)
    assert not any(o.modifiers.get(animate.MODIFIER) or o.animation_data
                   for o in _house_objects())
    assert animate.animate_house(house) == first
    assert sorted(a.name for a in bpy.data.actions) == actions
    animate.clear_animation()
    assert not any(o.modifiers.get(animate.MODIFIER) for o in _house_objects())
    assert not [a for a in bpy.data.actions if a.name.startswith("AIG_")]
    # with the environment, the sun and the sky too
    house = _fresh("small_house", environment=True)
    generator.setup_camera_and_light(house)
    animate.animate_house(house)
    generator.generate_house(house)
    generator.setup_camera_and_light(house)
    scene = bpy.context.scene
    assert scene.world.node_tree.animation_data is None and scene.animation_data is None
    assert bpy.data.objects["AIG_Sun"].animation_data is None
    props = bpy.data.objects["AIG_vegetation"].modifiers["AIG_Props"]
    from blender.materials import nodes as nd
    assert nd.get_modifier_input(props, "Grow") == 1.0


def test_the_camera_orbits_slowly_and_ends_on_the_static_view():
    import math

    from blender.environment import layout as layout_mod

    house = _fresh("small_house", environment=True)
    rig = generator.setup_camera_and_light(house)
    cam = rig["camera"]
    bpy.context.view_layer.update()
    static = cam.matrix_world.copy()
    centre = cam["aig_centre"]
    result = animate.animate_house(house)
    scene = bpy.context.scene
    start, end = result["frame_start"], result["frame_end"]
    degrees = result["orbit_degrees"]
    assert degrees == round(timeline.Timing().orbit * (end - start) / result["fps"], 2) > 30
    pivot = bpy.data.objects[animate.PIVOT]
    assert cam.parent == pivot and pivot.get("aig_type") == "camera_orbit"
    keys = [p for c in animate._fcurves(pivot) for p in c.keyframe_points]
    assert len(keys) == 2 and all(p.interpolation == "LINEAR" for p in keys)

    def pose(frame):
        scene.frame_set(frame)
        loc = cam.matrix_world.translation
        dx, dy, dz = loc.x - centre[0], loc.y - centre[1], loc.z - centre[2]
        return math.degrees(math.atan2(dy, dx)), math.hypot(dx, dy), dz

    azimuths, radii, heights = zip(*(pose(f) for f in range(start, end + 1)))
    # the last frame is the static render, the first one ``degrees`` before it
    scene.frame_set(end)
    assert all(abs(a - b) < 1e-4 for ra, rb in zip(cam.matrix_world, static) for a, b in zip(ra, rb))
    assert abs(azimuths[-1] - layout_mod.VIEW_AZIMUTH) < 0.01
    turned = [(b - a) % 360.0 for a, b in zip(azimuths, azimuths[1:])]
    assert abs(sum(turned) - degrees) < 0.01
    # constant speed, same distance and height: the whole house stays in the frame
    assert max(turned) - min(turned) < 1e-3
    assert max(radii) - min(radii) < 1e-3 and max(heights) - min(heights) < 1e-3
    # the camera always looks at the centre of the house
    for frame in (start, (start + end) // 2, end):
        scene.frame_set(frame)
        forward = cam.matrix_world.to_3x3() @ Vector((0.0, 0.0, -1.0))
        to_centre = (Vector(centre) - cam.matrix_world.translation).normalized()
        assert forward.dot(to_centre) > 0.9999
    # back to the fixed camera: no pivot, the static pose
    animate.clear_animation()
    assert animate.PIVOT not in bpy.data.objects and cam.parent is None
    assert all(abs(a - b) < 1e-4 for ra, rb in zip(cam.matrix_world, static) for a, b in zip(ra, rb))
    # orbit 0 = the camera does not move
    assert animate.animate_house(house, timing=timeline.Timing(orbit=0))["orbit_degrees"] == 0
    assert animate.PIVOT not in bpy.data.objects


def test_short_animation_renders_to_mp4():
    house = _fresh("small_house")
    generator.setup_camera_and_light(house)
    result = animate.animate_house(house, timing=timeline.Timing(fps=6, speed=3.0))
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.samples = 1
    scene.cycles.use_denoising = False
    scene.render.resolution_x, scene.render.resolution_y = 64, 48
    settings = scene.render.image_settings
    if hasattr(settings, "media_type"):
        settings.media_type = "VIDEO"
    settings.file_format = "FFMPEG"
    scene.render.ffmpeg.format = "MPEG4"
    scene.render.ffmpeg.codec = "H264"
    target = os.path.join(tempfile.mkdtemp(), "construction.mp4")
    scene.render.filepath = target
    scene.frame_start, scene.frame_end = 1, min(result["frame_end"], 8)
    bpy.ops.render.render(animation=True)
    assert os.path.exists(target) and os.path.getsize(target) > 1000
    with open(target, "rb") as handle:
        assert handle.read(12)[4:8] == b"ftyp"
