"""Home Builder 5 and our house: an experiment, not a feature (docs/HOME_BUILDER.md).

    docker compose --profile editor exec editor sh dev/editor/homebuilder_spike.sh [house.json]

In a GUI Blender (a second virtual display: Home Builder's layout views need a window):
1. enables Home Builder 5 and builds our house with our generator;
2. rebuilds each wall of the ground floor as a Home Builder wall (its geometry-nodes
   `GeoNodeWall`, from Python: length, thickness, height, position, rotation; corners mitred by
   Home Builder's own `update_all_wall_miters`), and hides our walls;
3. makes Home Builder's floor plan view (+ its 2D plan mesh) and one elevation, and renders them
   to $OUT_DIR/homebuilder/ (plan.png, elevation.png, model.png);
4. prints what worked, one `[hb]` line per step, and quits.

It only uses what Home Builder 5.2.4 has as Python (hb_types.GeoNodeWall, operators of
home_builder_layouts.*); placing doors, windows and cabinets is modal (mouse) in Home Builder.
"""

import math
import os
import sys
import time
import traceback

import bpy

REPO = os.environ.get("REPO_DIR", "/src")
sys.path.insert(0, REPO)

from blender.geometry import generator  # noqa: E402
from blender.model import House  # noqa: E402

HB = "home_builder_5"
OUT = os.path.join(os.environ.get("OUT_DIR", "/out"), "homebuilder")


def say(text):
    print("[hb] " + text, flush=True)


def enable_home_builder():
    zip_path = os.environ.get("HOME_BUILDER_ZIP")
    started = time.monotonic()
    bpy.ops.extensions.package_install_files(filepath=zip_path, repo="user_default",
                                             enable_on_install=True)
    name = next(n for n in bpy.context.preferences.addons.keys() if n.endswith("." + HB))
    say("Home Builder enabled as %s in %.1f s" % (name, time.monotonic() - started))
    return name


def window_override():
    window = bpy.context.window_manager.windows[0]
    area = next(a for a in window.screen.areas if a.type == "VIEW_3D")
    region = next(r for r in area.regions if r.type == "WINDOW")
    return dict(window=window, area=area, region=region)


def home_builder_walls(house, package):
    """Our ground-floor walls as Home Builder walls. Return them."""
    hb_types = sys.modules[package + ".hb_types"]
    walls_mod = sys.modules[package + ".operators.walls"]
    storey = min(house.floors, key=lambda f: f.level)
    created = []
    for wall in storey.walls(base_z=house.base_z(storey.level)):
        # Home Builder: origin at the start, along local +X, inner face at local Y=0 and the
        # thickness towards +Y. Ours: the line between start and end is the middle of the wall.
        angle = wall.angle
        normal = (-math.sin(angle), math.cos(angle))
        hb = hb_types.GeoNodeWall()
        hb.create("HB_" + wall.id)
        hb.set_input("Length", wall.length)
        hb.set_input("Thickness", wall.thickness)
        hb.set_input("Height", wall.height)
        hb.obj.location = (wall.start[0] - normal[0] * wall.thickness / 2,
                           wall.start[1] - normal[1] * wall.thickness / 2, wall.base_z)
        hb.obj.rotation_euler.z = angle
        hb.obj["WALL_TYPE"] = "Exterior" if wall.exterior else "Interior"
        hb.obj["aig_wall"] = wall.id  # the link back to our model
        created.append(hb.obj)
    bpy.context.view_layer.update()
    walls_mod.update_all_wall_miters()
    return created


def render(scene, path):
    scene.render.filepath = path
    scene.render.image_settings.file_format = "PNG"
    with bpy.context.temp_override(**window_override(), scene=scene):
        bpy.ops.render.render(write_still=True, scene=scene.name)
    return os.path.getsize(path)


def run(path):
    os.makedirs(OUT, exist_ok=True)
    package = enable_home_builder()
    scene = bpy.context.scene
    for obj in list(scene.objects):
        bpy.data.objects.remove(obj)
    scene.unit_settings.system, scene.unit_settings.length_unit = "METRIC", "METERS"
    house = House.load(path)
    generator.generate_house(house, scene=scene, environment=False)
    say("our house: %s, %d objects" % (house.summary(), len(scene.objects)))

    walls = home_builder_walls(house, package)
    ours = [o for o in scene.objects if str(o.get("aig_target", "")).startswith("wall:")]
    for obj in ours:
        obj.hide_set(True)
        obj.hide_render = True
    ok = [w for w in walls if w.modifiers and w.evaluated_get(
        bpy.context.evaluated_depsgraph_get()).data.vertices]
    say("Home Builder walls: %d created, %d with geometry; our %d walls hidden"
        % (len(walls), len(ok), len(ours)))
    angles = sorted({round(math.degrees(sys.modules[package + ".hb_types"].GeoNodeWall(w)
                                        .get_input("Left Angle")), 1) for w in walls})
    say("mitre angles (Left Angle, deg) set by Home Builder: %s" % angles)
    with bpy.context.temp_override(**window_override()):
        say("model.png %d bytes" % render_view(scene))

    main = scene
    with bpy.context.temp_override(**window_override()):
        result = bpy.ops.home_builder_layouts.create_plan_view()
    plan = bpy.context.window.scene
    say("create_plan_view: %s -> scene %r (IS_PLAN_VIEW=%s, camera=%s)"
        % (result, plan.name, bool(plan.get("IS_PLAN_VIEW")), plan.camera and plan.camera.name))
    with bpy.context.temp_override(**window_override(), scene=plan):
        result = bpy.ops.home_builder_layouts.generate_2d_plan()
    meshes = [o for o in plan.objects if o.get("IS_2D_PLAN_MESH")]
    say("generate_2d_plan: %s, %d plan mesh(es), %d vertices"
        % (result, len(meshes), sum(len(o.data.vertices) for o in meshes)))
    say("plan.png %d bytes (engine %s)" % (render(plan, os.path.join(OUT, "plan.png")),
                                           plan.render.engine))

    bpy.context.window.scene = main
    longest = max(walls, key=lambda w: sys.modules[package + ".hb_types"].GeoNodeWall(w)
                  .get_input("Length"))
    bpy.context.view_layer.objects.active = longest
    longest.select_set(True)
    with bpy.context.temp_override(**window_override(), object=longest, active_object=longest):
        result = bpy.ops.home_builder_layouts.create_elevation_view()
    elevation = bpy.context.window.scene
    say("create_elevation_view(%s): %s -> scene %r" % (longest.name, result, elevation.name))
    say("elevation.png %d bytes" % render(elevation, os.path.join(OUT, "elevation.png")))
    say("layout scenes: %s" % [s.name for s in bpy.data.scenes if s.get("IS_LAYOUT_VIEW")])
    bpy.ops.wm.save_as_mainfile(filepath=os.path.join(OUT, "homebuilder_spike.blend"))
    say("saved %s" % os.path.join(OUT, "homebuilder_spike.blend"))
    say("done")


def render_view(scene):
    """A quick OpenGL capture of the 3D view with the Home Builder walls."""
    path = os.path.join(OUT, "model.png")
    override = window_override()
    space = override["area"].spaces.active
    space.shading.type = "SOLID"
    view = space.region_3d
    view.view_perspective = "PERSP"
    from mathutils import Euler

    view.view_rotation = Euler((math.radians(55), 0, math.radians(-35))).to_quaternion()
    view.view_location = (6.0, 5.0, 1.0)
    view.view_distance = 26.0
    scene.render.filepath = path
    bpy.ops.render.opengl(write_still=True, view_context=True)
    return os.path.getsize(path)


def start():
    try:
        run(ARGS[0] if ARGS else os.path.join(REPO, "examples", "cottage.json"))
    except Exception:  # noqa: BLE001
        traceback.print_exc()
        say("FAILED")
    bpy.ops.wm.quit_blender()
    return None


ARGS = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
bpy.context.preferences.view.show_splash = False
bpy.app.timers.register(start, first_interval=1.0)
