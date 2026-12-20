"""Benchmark of a site of many houses in Blender (README section 24, Fase 15).

    blender --background --factory-startup --python bench/village.py -- \
        --houses 100 --trees 1000 --decor 10000 --mode lod --render out/village.png --json out/village.json

Builds a village (blender/geometry/site.py: ``--mode naive`` = every house generated on its own,
``instanced`` = each distinct house once + collection instances, ``lod`` = instanced + far houses
as proxies) from the examples in a few styles, then measures: the build, the evaluation of the
depsgraph, what the scene holds (objects, instances, vertices and triangles evaluated), the peak
memory, and a Cycles CPU render (``--samples``, ``--res``). Prints one JSON line ``BENCH {...}``.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import resource
import sys
import time

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if REPO not in sys.path:
    sys.path.insert(0, REPO)

import bpy  # noqa: E402

from blender.geometry import site  # noqa: E402
from blender.model import House  # noqa: E402

VARIANTS = (("cottage", "cottage"), ("medieval_house", "medieval"), ("small_house", "modern"),
            ("cottage", "fantasy"), ("medieval_house", "cottage"), ("small_house", "fantasy"))


def args_of(argv):
    p = argparse.ArgumentParser()
    p.add_argument("--houses", type=int, default=10)
    p.add_argument("--trees", type=int, default=0)
    p.add_argument("--decor", type=int, default=0)
    p.add_argument("--mode", choices=("naive", "instanced", "lod"), default="lod")
    p.add_argument("--lod", type=float, default=70.0)
    p.add_argument("--variants", type=int, default=len(VARIANTS))
    p.add_argument("--render", default="")
    p.add_argument("--json", default="")
    p.add_argument("--samples", type=int, default=4)
    p.add_argument("--res", type=int, nargs=2, default=(640, 360))
    return p.parse_args(argv[argv.index("--") + 1:] if "--" in argv else [])


def houses(n):
    out = []
    for name, style in VARIANTS[:n]:
        h = House.load(os.path.join(REPO, "examples", name + ".json"))
        h.style = style
        out.append(h)
    return out


def evaluated(scene):
    """(objects, instances, vertices, triangles) after the depsgraph evaluation."""
    dg = bpy.context.evaluated_depsgraph_get()
    objects = instances = verts = tris = 0
    cache = {}
    for inst in dg.object_instances:
        obj = inst.object
        if inst.is_instance:
            instances += 1
        else:
            objects += 1
        if obj.type == "MESH":
            mesh = obj.data
            if mesh.name not in cache:
                cache[mesh.name] = (len(mesh.vertices), sum(len(p.vertices) - 2 for p in mesh.polygons))
            v, t = cache[mesh.name]
            verts += v
            tris += t
    return objects, instances, verts, tris


def main():
    a = args_of(sys.argv)
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    scene = bpy.context.scene
    places = site.placements(houses(a.variants), a.houses)
    extent = max(max(abs(x), abs(y)) for _, x, y, _ in places) + 20.0
    cam_pos = (-extent * 1.05, -extent * 1.05, extent * 0.75)
    out = {"houses": a.houses, "trees": a.trees, "decor": a.decor, "mode": a.mode, "variants": a.variants}

    t0 = time.perf_counter()
    stats = site.build_site(places, trees=a.trees, decor=a.decor, mode=a.mode, camera=cam_pos, lod=a.lod)
    out["build_s"] = round(time.perf_counter() - t0, 3)
    out.update(stats)

    # a ground, a camera looking at the middle, a sun
    bpy.ops.mesh.primitive_plane_add(size=extent * 2.4)
    scene.camera = bpy.data.objects.new("bench_camera", bpy.data.cameras.new("bench_camera"))
    scene.collection.objects.link(scene.camera)
    scene.camera.location = cam_pos
    d = [-c for c in cam_pos]
    scene.camera.rotation_euler = (math.atan2(math.hypot(d[0], d[1]), -d[2]), 0.0, math.atan2(d[1], d[0]) - math.pi / 2)
    scene.camera.data.clip_end = extent * 6
    sun = bpy.data.objects.new("bench_sun", bpy.data.lights.new("bench_sun", "SUN"))
    sun.rotation_euler = (0.8, 0.2, 0.6)
    scene.collection.objects.link(sun)

    t0 = time.perf_counter()
    bpy.context.view_layer.update()
    objects, instances, verts, tris = evaluated(scene)
    out["evaluate_s"] = round(time.perf_counter() - t0, 3)
    out.update(objects=objects, instances=instances, verts=verts, tris=tris)

    if a.render:
        r = scene.render
        r.engine = "CYCLES"
        scene.cycles.device = "CPU"
        scene.cycles.samples = a.samples
        scene.cycles.use_denoising = False
        r.resolution_x, r.resolution_y = a.res
        r.resolution_percentage = 100
        r.filepath = a.render
        t0 = time.perf_counter()
        bpy.ops.render.render(write_still=True)
        out["render_s"] = round(time.perf_counter() - t0, 3)
    out["peak_rss_mb"] = round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0, 1)
    print("BENCH " + json.dumps(out), flush=True)
    if a.json:
        with open(a.json, "w") as fh:
            json.dump(out, fh, indent=1)


main()
