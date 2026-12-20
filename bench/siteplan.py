"""Benchmark of a real site plan of many buildings (docs/MULTI_BUILDING.md; #30's bench, on the
model instead of a view-only village).

    blender --background --factory-startup --python bench/siteplan.py -- \\
        --buildings 100 --trees 60 --render /src/out/site.png --site-json /src/out/site.json

Makes a site plan of N buildings (the examples in 6 styles, on a grid, turned by multiples of
90 degrees) and measures:

* the model (pure Python, what every change of the site costs the MCP server): an edit of one
  building, a move, the soft rules of the site cold and with the per-house cache, the JSON;
* Blender (blender/geometry/siteplan.py): the first build (each distinct house once, instances,
  one ground), an edit of one building (one house generated again), a move (no house generated),
  the evaluated scene, the peak memory and a Cycles CPU render.

Prints one JSON line ``BENCH {...}``; ``--site-json`` writes the site (bench/siteplan_web.mjs
loads it in the 3D view).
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
for path in (REPO, os.path.join(REPO, "service")):
    if path not in sys.path:
        sys.path.insert(0, path)

import bpy  # noqa: E402

from app import commands  # noqa: E402
from blender.environment.site_layout import SiteLayout  # noqa: E402
from blender.geometry import siteplan as site_geo  # noqa: E402
from blender.model import House, rules  # noqa: E402
from blender.model.siteplan import Building, Ground, SitePlan  # noqa: E402

VARIANTS = (("cottage", "cottage"), ("medieval_house", "medieval"), ("small_house", "modern"),
            ("cottage", "fantasy"), ("medieval_house", "cottage"), ("small_house", "fantasy"))
EXAMPLES = os.path.join(REPO, "examples")


def args_of(argv):
    p = argparse.ArgumentParser()
    p.add_argument("--buildings", type=int, default=20)
    p.add_argument("--trees", type=int, default=60)
    p.add_argument("--spacing", type=float, default=26.0)
    p.add_argument("--render", default="")
    p.add_argument("--site-json", default="")
    p.add_argument("--json", default="")
    p.add_argument("--samples", type=int, default=4)
    p.add_argument("--res", type=int, nargs=2, default=(640, 360))
    p.add_argument("--no-blender", action="store_true", help="only the model numbers")
    return p.parse_args(argv[argv.index("--") + 1:] if "--" in argv else [])


def make_site(n, spacing, trees):
    """N buildings on a square grid (each a copy of one of the 6 variants), the first one at the
    origin; every 4th turned 90 degrees."""
    houses = []
    for name, style in VARIANTS:
        h = House.load(os.path.join(EXAMPLES, name + ".json"))
        h.style = style
        houses.append(h)
    side = max(1, math.ceil(math.sqrt(n)))
    plan = SitePlan.of(House.from_dict(houses[0].to_dict()))
    plan.expand()
    plan.ground.tree_count = trees
    import copy

    for i in range(1, n):
        h = copy.deepcopy(houses[i % len(houses)])
        h.name = "%s_%d" % (h.name, i + 1)
        plan.buildings.append(Building("b%d" % (i + 1), h, (i % side) * spacing, (i // side) * spacing,
                                       90.0 if i % 4 == 3 else 0.0))
    plan.normalize()
    plan.validate()
    return plan


def timed(fn, repeat=1):
    t0 = time.perf_counter()
    for _ in range(repeat):
        out = fn()
    return out, round((time.perf_counter() - t0) / repeat, 4)


def model_numbers(plan, out):
    middle = plan.buildings[len(plan.buildings) // 2].id
    _, out["model_edit_s"] = timed(lambda: commands.execute(plan, [{"action": "add_window", "building": middle}], EXAMPLES), 3)
    _, out["model_move_s"] = timed(lambda: commands.execute(plan, [{"action": "move_building", "building": middle, "dx": 1}], EXAMPLES), 3)
    _, out["model_validate_s"] = timed(lambda: plan.validate())
    data, out["to_dict_s"] = timed(lambda: plan.to_dict())
    out["json_kb"] = round(len(json.dumps(data)) / 1024.0, 1)
    _, out["from_dict_s"] = timed(lambda: SitePlan.from_dict(data))
    cache = {}
    _, out["rules_cold_s"] = timed(lambda: rules.check_site(plan, cache))
    edited, _ = commands.execute(plan, [{"action": "add_window", "building": middle}], EXAMPLES)
    _, out["rules_after_edit_s"] = timed(lambda: rules.check_site(edited, cache))  # one house again
    lay, out["layout_s"] = timed(lambda: SiteLayout(plan))
    props, out["props_s"] = timed(lambda: lay.props())
    out["props"] = len(props)
    return middle


def evaluated():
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
    plan, make_s = timed(lambda: make_site(a.buildings, a.spacing, a.trees))
    out = {"buildings": len(plan.buildings), "distinct": len({site_geo.model.key(b.house) for b in plan.buildings}),
           "trees": a.trees, "make_s": make_s}
    middle = model_numbers(plan, out)
    if a.site_json:
        plan.save(a.site_json)
    if not a.no_blender:
        for obj in list(bpy.data.objects):
            bpy.data.objects.remove(obj, do_unlink=True)
        scene = bpy.context.scene
        stats, out["blender_build_s"] = timed(lambda: site_geo.generate_site(plan, scene))
        out["blender_build"] = stats
        edited, _ = commands.execute(plan, [{"action": "add_window", "building": middle}], EXAMPLES)
        stats, out["blender_edit_s"] = timed(lambda: site_geo.generate_site(edited, scene))
        out["blender_edit"] = {k: stats[k] for k in ("generated", "reused", "purged", "ground")}
        moved, _ = commands.execute(edited, [{"action": "move_building", "building": middle, "dx": 1}], EXAMPLES)
        stats, out["blender_move_s"] = timed(lambda: site_geo.generate_site(moved, scene))
        out["blender_move"] = {k: stats[k] for k in ("generated", "reused", "purged", "ground")}
        site_geo.setup_site_camera(moved, scene)
        t0 = time.perf_counter()
        bpy.context.view_layer.update()
        objects, instances, verts, tris = evaluated()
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
            _, out["render_s"] = timed(lambda: bpy.ops.render.render(write_still=True))
    out["peak_rss_mb"] = round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0, 1)
    print("BENCH " + json.dumps(out), flush=True)
    if a.json:
        with open(a.json, "w") as fh:
            json.dump(out, fh, indent=1)


main()
