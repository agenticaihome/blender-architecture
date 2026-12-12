"""Run by Blender before build_house.py (--python render_progress.py --python build_house.py).

Blender 5.x prints no line for each sample in --background mode, so this prints the render
statistics ("... | Sample 12/24") for service/app/render.py to read, and "Frame n/N" after
each frame of an animation. The handler is
persistent: build_house.py loads the factory settings, which drops the other handlers.
"""

import sys

import bpy
from bpy.app.handlers import persistent


@persistent
def _stats(text, *args):
    print("[progress] %s" % text, flush=True)
    sys.stdout.flush()


@persistent
def _frame(scene, *args):
    # an animation (build_house.py --animate): one line per finished frame
    step = max(1, scene.frame_step)
    print("[progress] Frame %d/%d" % ((scene.frame_current - scene.frame_start) // step + 1,
                                      len(range(scene.frame_start, scene.frame_end + 1, step))),
          flush=True)


bpy.app.handlers.render_stats.append(_stats)
bpy.app.handlers.render_post.append(_frame)
