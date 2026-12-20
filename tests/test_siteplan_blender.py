"""A site plan of several buildings in Blender (docs/MULTI_BUILDING.md,
blender/geometry/siteplan.py): identical buildings share one generated source, an edit
regenerates only its building, moving one only moves its instance, one ground for all, the
live link and build_house.py take a site. Run by tests/run_in_blender.py."""

import json
import os
import subprocess
import sys
import tempfile

import bpy

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
for path in (REPO, os.path.join(REPO, "service")):
    if path not in sys.path:
        sys.path.insert(0, path)

from app import commands as cmds  # noqa: E402
from blender import live  # noqa: E402
from blender.geometry import generator  # noqa: E402
from blender.geometry import siteplan as site_geo  # noqa: E402
from blender.model import House  # noqa: E402
from blender.model.siteplan import SitePlan  # noqa: E402

EXAMPLES = os.path.join(REPO, "examples")


def _village():
    """small_house + a copy north + a modern one east (3 buildings, 2 distinct houses)."""
    plan = SitePlan.of(House.load(os.path.join(EXAMPLES, "small_house.json")))
    plan, _ = cmds.execute(plan, [{"action": "add_building", "copy": "b1", "side": "north"},
                                  {"action": "add_building", "example": "small_house", "side": "east",
                                   "of": "b1", "name": "modern_1"},
                                  {"action": "modify_house", "style": "modern"}], EXAMPLES)
    return plan  # b2 is a copy of b1 (another name, the same geometry key)


def _empties():
    coll = bpy.data.collections.get(site_geo.SITE)
    return {o["aig_building"]: o for o in coll.objects} if coll else {}


def _reset():
    site_geo.clear_site()
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)


def test_a_site_of_three_buildings():
    _reset()
    plan = _village()
    stats = site_geo.generate_site(plan)
    assert stats["buildings"] == 3 and stats["instances"] == 3
    assert stats["generated"] == 2 and stats["ground"] == "built"  # b1 and b2 share one source
    empties = _empties()
    assert sorted(empties) == ["b1", "b2", "b3"]
    assert empties["b1"].instance_collection is empties["b2"].instance_collection
    assert empties["b1"].instance_collection is not empties["b3"].instance_collection
    b3 = plan.building("b3")
    assert tuple(empties["b3"].matrix_world.translation)[:2] == (b3.x, b3.y)
    ground = bpy.data.collections[site_geo.GROUND]
    kinds = {o.get("aig_type") for o in ground.objects}
    assert "terrain" in kinds and "path" in kinds
    assert bpy.data.collections.get("AIG_House") is None  # no house of its own
    assert SitePlan.from_json(bpy.context.scene[generator.SCENE_KEY]).to_dict() == plan.to_dict()


def test_an_edit_regenerates_only_its_building_and_a_move_only_moves():
    _reset()
    plan = _village()
    site_geo.generate_site(plan)
    plan, _ = cmds.execute(plan, [{"action": "add_window", "building": "b3"}], EXAMPLES)
    stats = site_geo.generate_site(plan)
    assert stats["generated"] == 1 and stats["reused"] == 1 and stats["purged"] == 1
    assert stats["ground"] == "kept"  # a window changes no pad and no path
    moved, _ = cmds.execute(plan, [{"action": "move_building", "building": "b3", "dx": 4}], EXAMPLES)
    stats = site_geo.generate_site(moved)
    assert stats["generated"] == 0 and stats["reused"] == 2 and stats["ground"] == "built"
    assert abs(_empties()["b3"].matrix_world.translation.x - moved.building("b3").x) < 1e-5
    turned, _ = cmds.execute(moved, [{"action": "rotate_building", "building": "b1", "by": 90}], EXAMPLES)
    stats = site_geo.generate_site(turned)
    assert stats["generated"] == 0


def test_the_live_link_takes_a_site_and_a_house_again():
    _reset()
    handle = live.blender_handler()
    plan = _village()
    reply = handle({"cmd": "set_house", "house": plan.to_dict()})
    assert reply["ok"] and reply["site"]["instances"] == 3, reply
    got = handle({"cmd": "get_house"})["house"]
    assert got == plan.to_dict()
    edited, _ = cmds.execute(plan, [{"action": "add_window", "building": "b1"}], EXAMPLES)
    reply = handle({"cmd": "set_house", "house": edited.to_dict()})
    # b1 had the same geometry as its copy b2: b1 is generated again, b2 and b3 keep theirs
    assert reply["site"]["generated"] == 1 and reply["site"]["reused"] == 2 and reply["site"]["purged"] == 0
    house = House.load(os.path.join(EXAMPLES, "cottage.json"))
    reply = handle({"cmd": "set_house", "house": house.to_dict()})
    assert reply["ok"] and bpy.data.collections.get(site_geo.SITE) is None
    assert bpy.data.collections.get(site_geo.SOURCES) is None
    assert handle({"cmd": "get_house"})["house"] == house.to_dict()


def test_animation_frame_puts_the_building_at_the_origin():
    _reset()
    plan = _village()
    stats = site_geo.generate_site(plan, real="b3", frame="b3")
    assert stats["real"] == "b3" and stats["instances"] == 2
    house = bpy.data.collections["AIG_House"]
    assert house.all_objects  # the real one, where the animation finds it
    lo, hi, _ = site_geo.site_box(plan, frame="b3")
    assert lo.x < 0 < hi.x or lo.y < 0 < hi.y  # the others around it


def test_build_house_renders_a_site():
    plan = _village()
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "site.json")
        plan.save(path)
        png = os.path.join(tmp, "site.png")
        out = subprocess.run([bpy.app.binary_path, "--background", "--factory-startup", "--python",
                              os.path.join(REPO, "build_house.py"), "--", path, "--render", png,
                              "--width", "160", "--height", "120", "--samples", "1"],
                             capture_output=True, text=True, timeout=600)
        log = out.stdout + out.stderr
        assert out.returncode == 0, log[-2000:]
        assert "2 house(s) generated, 3 instance(s)" in log, log[-1500:]
        assert os.path.getsize(png) > 1000
