"""How fast Blender draws the 3D view of the house on this machine (the CPU: Mesa llvmpipe, or a
GPU). dev/editor/bench.sh runs it on a second virtual display of the editor container:

    docker compose --profile editor exec editor sh dev/editor/bench.sh [house.json]

For each case it times `wm.redraw_timer` (the redraw of the 3D view only, no VNC) and prints
milliseconds per frame and frames per second, then quits.
"""

import math
import os
import sys
import time

import bpy
from mathutils import Euler

REPO = os.environ.get("REPO_DIR", "/src")
sys.path.insert(0, REPO)

from blender.geometry import generator  # noqa: E402
from blender.model import House  # noqa: E402


def say(text):
    print("[bench] " + text, flush=True)


def view3d():
    for window in bpy.context.window_manager.windows:
        for area in window.screen.areas:
            if area.type == "VIEW_3D":
                region = next(r for r in area.regions if r.type == "WINDOW")
                return window, area, region
    raise RuntimeError("no 3D view")


def timed(label, iterations=30):
    window, area, region = view3d()
    with bpy.context.temp_override(window=window, area=area, region=region):
        bpy.ops.wm.redraw_timer(type="DRAW", iterations=3)  # warm up (shaders, buffers)
        started = time.perf_counter()
        bpy.ops.wm.redraw_timer(type="DRAW", iterations=iterations)
        ms = (time.perf_counter() - started) * 1000 / iterations
    say("%-40s %7.1f ms/frame  %5.1f fps  (%dx%d)" % (label, ms, 1000 / ms, region.width, region.height))


def run(path):
    import gpu

    say("GPU: %s | %s" % (gpu.platform.renderer_get(), gpu.platform.version_get()))
    for obj in list(bpy.context.scene.objects):
        bpy.data.objects.remove(obj)
    house = House.load(path)
    started = time.perf_counter()
    generator.generate_house(house, scene=bpy.context.scene)
    say("%s generated in %.2f s, %d objects" % (os.path.basename(path),
                                               time.perf_counter() - started,
                                               len(bpy.context.scene.objects)))
    window, area, region = view3d()
    space = area.spaces.active
    view = space.region_3d
    view.view_perspective = "PERSP"
    view.view_rotation = Euler((math.radians(62), 0.0, math.radians(-38))).to_quaternion()
    view.view_location = (house.width / 2, house.depth / 2, 2.0)
    view.view_distance = 2.3 * max(house.width, house.depth)
    space.clip_end = 1000.0
    space.shading.type = "SOLID"
    space.shading.color_type = "MATERIAL"
    timed("solid, whole scene")
    hidden = [o for o in bpy.context.scene.objects  # the environment (environment/*.py)
              if o.get("aig_type") in ("terrain", "terrain_far", "path", "vegetation", "forest")]
    for obj in hidden:
        obj.hide_viewport = True
    timed("solid, house only (%d objects hidden)" % len(hidden))
    for obj in hidden:
        obj.hide_viewport = False
    space.shading.type = "WIREFRAME"
    timed("wireframe, whole scene")
    space.shading.type = "MATERIAL"
    timed("material preview (EEVEE), whole scene", iterations=5)
    say("done")
    bpy.ops.wm.quit_blender()


def start():
    try:
        run(ARGS[0] if ARGS else os.path.join(REPO, "examples", "cottage.json"))
    except Exception:  # noqa: BLE001
        import traceback

        traceback.print_exc()
        bpy.ops.wm.quit_blender()
    return None


ARGS = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
bpy.context.preferences.view.show_splash = False
bpy.app.timers.register(start, first_interval=1.0)
