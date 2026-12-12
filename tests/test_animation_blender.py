"""Construction animation tests (README section 16). They MUST run inside Blender:

    blender --background --python tests/run_in_blender.py

Plain functions, collected by the runner like ``test_geometry.py``.
"""

from __future__ import annotations

import os
import sys
import tempfile

import bpy

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if REPO not in sys.path:
    sys.path.insert(0, REPO)

from blender.animation import animate, timeline  # noqa: E402
from blender.geometry import common, generator  # noqa: E402
from blender.model import House  # noqa: E402

EXAMPLES = os.path.join(REPO, "examples")
HOUSE_KINDS = ("Walls", "Floors", "Roof", "Openings")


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
    assert set(found) == planned  # and every event has its objects


def test_keyframes_exist_for_every_element():
    _fresh("cottage", stone=True)
    result = animate.animate_house(generator.load_model(), timing=timeline.Timing(fps=12))
    assert all(e["objects"] > 0 for e in result["events"]), result["events"]
    for obj in _house_objects():
        mod = obj.modifiers.get(animate.MODIFIER)
        assert mod is not None and obj.modifiers[-1] == mod, obj.name  # the last modifier
        curves = animate._fcurves(obj)
        assert curves and all(len(c.keyframe_points) >= 2 for c in curves), obj.name
    scene = bpy.context.scene
    assert (scene.frame_start, scene.frame_end) == (result["frame_start"], result["frame_end"])
    assert scene.render.fps == 12 and scene.frame_current == scene.frame_end


def test_first_frame_is_the_empty_site_and_last_frame_the_static_house():
    house = _fresh("cottage", stone=True, environment=True)
    static = _evaluated(_house_objects())
    result = animate.animate_house(house)
    scene = bpy.context.scene
    scene.frame_set(1)
    empty = _evaluated(_house_objects())
    assert all(count == 0 for count, _ in empty.values()), \
        [n for n, (c, _) in empty.items() if c][:5]
    # the terrain and the trees are there from the start
    assert bpy.data.objects["AIG_terrain"].data.vertices
    scene.frame_set(result["frame_end"])
    assert _evaluated(_house_objects()) == static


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
