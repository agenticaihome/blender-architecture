"""The start of the GUI Blender of the editor (dev/editor/start.sh):

    blender --python dev/editor/startup.py -- ai_glade_house-0.1.0.zip

1. installs and enables our add-on from its zip (as PR #6's `addon` service does) and, when
   $HOME_BUILDER_ZIP is there, Home Builder 5;
2. opens the house: $EDITOR_BLEND (a .blend) or $EDITOR_HOUSE (a house JSON, default
   examples/cottage.json) built by the generator, in metres;
3. starts the live link (blender/live.py) on $AIG_LIVE_HOST:$AIG_LIVE_PORT: the chat and the MCP
   tools send their house there and it is rebuilt in this scene;
4. frames the house in the 3D view (solid shading with the colours of the materials: cheap on
   the CPU) and opens the sidebar (N) with the AI GLADE and Home Builder tabs.

Every line it prints starts with [editor].
"""

import functools
import math
import os
import sys
import time
import traceback

import bpy
from mathutils import Euler

ADDON_ID = "ai_glade_house"
HOME_BUILDER_ID = "home_builder_5"


def say(text):
    print("[editor] " + text, flush=True)


def install(path, extension_id):
    """Install an extension zip in the user repository and enable it; return its module."""
    started = time.monotonic()
    result = bpy.ops.extensions.package_install_files(filepath=path, repo="user_default",
                                                      enable_on_install=True)
    module = next((name for name in bpy.context.preferences.addons.keys()
                   if name.endswith("." + extension_id)), None)
    if "FINISHED" not in result or module is None:
        raise RuntimeError("%s: not enabled (%s)" % (os.path.basename(path), result))
    say("enabled %s in %.1f s" % (module, time.monotonic() - started))
    return sys.modules[module]


def open_house(package):
    scene = bpy.context.scene
    blend = os.environ.get("EDITOR_BLEND")
    if blend:
        bpy.ops.wm.open_mainfile(filepath=blend)
        say("opened %s" % blend)
        return
    for obj in list(scene.objects):  # the cube, camera and light of the startup file
        bpy.data.objects.remove(obj)
    scene.unit_settings.system = "METRIC"
    scene.unit_settings.length_unit = "METERS"
    path = os.environ.get("EDITOR_HOUSE") or os.path.join(
        os.environ.get("REPO_DIR", "/src"), "examples", "cottage.json")
    house = package.model.House.load(path)
    house.validate()
    started = time.monotonic()
    package.geometry.generator.generate_house(house, scene=scene)
    package.addon.scene_manager.model_to_props(house, scene.aig_house)
    scene.aig_house.json_path = path
    say("house %s: %s in %.1f s" % (os.path.basename(path), house.summary(),
                                    time.monotonic() - started))


def frame_view(package):
    """In a timer: the window exists then. A 3/4 view of the house in perspective, solid
    shading with the colours of the materials, the sidebar (N) open on the AI GLADE tab."""
    house = package.geometry.generator.load_model(bpy.context.scene)
    size = max(house.width, house.depth) if house else 12.0
    centre = (house.width / 2, house.depth / 2, 2.0) if house else (0.0, 0.0, 1.0)
    for window in bpy.context.window_manager.windows:
        for area in window.screen.areas:
            if area.type != "VIEW_3D":
                continue
            space = area.spaces.active
            space.shading.type = "SOLID"
            space.shading.color_type = "MATERIAL"
            space.shading.light = "STUDIO"
            space.show_region_ui = True
            space.clip_end = 1000.0
            view = space.region_3d
            view.view_perspective = "PERSP"
            view.view_rotation = Euler((math.radians(62), 0.0, math.radians(-38))).to_quaternion()
            view.view_location = centre
            view.view_distance = 2.3 * size
            for region in area.regions:
                if region.type == "UI":
                    try:  # Blender >= 4.2: the tab of the sidebar
                        region.active_panel_category = "AI GLADE"
                    except (AttributeError, TypeError):
                        pass
            area.tag_redraw()
    say("ready")
    return None


def main(addon_zip):
    prefs = bpy.context.preferences
    prefs.view.show_splash = False  # no splash and no "Quick Setup" over the house
    prefs.use_preferences_save = False
    package = install(addon_zip, ADDON_ID)
    builder = os.environ.get("HOME_BUILDER_ZIP")
    if builder and os.path.exists(builder) and os.environ.get("EDITOR_HOME_BUILDER", "1") != "0":
        try:
            install(builder, HOME_BUILDER_ID)
        except Exception:  # noqa: BLE001 (the editor works without it)
            traceback.print_exc()
            say("Home Builder 5 is NOT enabled")
    open_house(package)
    host, port = package.live.start(host=os.environ.get("AIG_LIVE_HOST"),
                                    port=int(os.environ.get("AIG_LIVE_PORT", package.live.PORT)))
    say("live link on %s:%d" % (host, port))
    bpy.app.timers.register(functools.partial(frame_view, package), first_interval=1.0)


if __name__ == "__main__":
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    if len(argv) != 1:
        raise SystemExit("usage: blender --python dev/editor/startup.py -- ADDON.zip")
    try:
        main(argv[0])
    except Exception:
        traceback.print_exc()
        say("FAILED")
