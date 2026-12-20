"""Tests of the site plan of many buildings (docs/MULTI_BUILDING.md): model, migration, JSON,
validation, the site edits, the routing of the commands and the ground layout."""

import copy
import glob
import json
import math
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(REPO, "service"))
sys.path.insert(0, REPO)

from app import commands as cmds  # noqa: E402
from blender.environment.site_layout import SiteLayout  # noqa: E402
from blender.model import House, ValidationError, rules, siteplan  # noqa: E402
from blender.model.siteplan import SitePlan  # noqa: E402
from blender.physics import energy  # noqa: E402

EXAMPLES = os.path.join(REPO, "examples")


def cottage():
    return House.load(os.path.join(EXAMPLES, "cottage.json"))


def run(plan, *batch):
    out, _ = cmds.execute(plan, list(batch), EXAMPLES)
    return out


def village(n=3):
    """The cottage and n-1 more buildings east of it (b2, b3...)."""
    plan = SitePlan.of(cottage())
    for _ in range(n - 1):
        plan = run(plan, {"action": "add_building", "side": "east", "of": plan.buildings[-1].id})
    return plan


# -- one building = one house ------------------------------------------------------------------

@pytest.mark.parametrize("path", sorted(glob.glob(os.path.join(EXAMPLES, "*.json"))))
def test_every_house_json_loads_and_saves_identical(path):
    data = json.load(open(path, encoding="utf-8"))
    plan = SitePlan.from_dict(data)
    assert plan.single and plan.buildings[0].id == "b1" and plan.active == "b1"
    house = House.from_dict(data)
    assert plan.to_dict() == house.to_dict()
    assert plan.to_json() == house.to_json()  # byte for byte
    plan.validate()


def test_add_then_remove_gives_back_the_same_json():
    plan = SitePlan.of(cottage())
    before = plan.to_json()
    two = run(plan, {"action": "add_building", "side": "north"})
    assert not two.single and two.ground is not None and len(two.buildings) == 2
    back = run(two, {"action": "remove_building", "building": "b2"})
    assert back.single and back.to_json() == before
    # a House in, a House out while there is one building (every caller of before)
    h, _ = cmds.execute(cottage(), [{"action": "add_building"}, {"action": "remove_building"}], EXAMPLES)
    assert isinstance(h, House) and h.to_json() == before


def test_house_from_dict_names_a_site():
    with pytest.raises(ValidationError, match="site plan of 2 buildings"):
        House.from_dict(village(2).to_dict())


# -- the site JSON -----------------------------------------------------------------------------

def test_site_json_round_trip_and_shape():
    plan = run(village(3), {"action": "rotate_building", "building": "b2", "by": 90},
               {"action": "add_tree", "x": 2, "y": -6},
               {"action": "set_site", "zone": "D3", "north": 10})
    data = plan.to_dict()
    assert set(data) == {"schema_version", "site_plan", "terrain", "site", "buildings"}
    assert data["site_plan"]["active"] == plan.active and data["site"]["zone"] == "D3"
    for item in data["buildings"]:
        assert set(item) == {"id", "x", "y", "rotation", "house"}
        assert "terrain" not in item["house"] and "site" not in item["house"]
        assert "tree_count" not in item["house"]["house"]
    again = SitePlan.from_dict(json.loads(json.dumps(data)))
    assert again.to_dict() == data
    again.validate()


def test_ids_are_never_reused_and_names_are_unique():
    plan = village(3)
    assert [b.id for b in plan.buildings] == ["b1", "b2", "b3"]
    assert len({b.name for b in plan.buildings}) == 3
    plan = run(plan, {"action": "remove_building", "building": "b2"}, {"action": "add_building"})
    assert [b.id for b in plan.buildings] == ["b1", "b3", "b4"]
    with pytest.raises(cmds.CommandError, match="already a building named cottage"):
        run(plan, {"action": "add_building", "name": "cottage"})


@pytest.mark.parametrize("ref", ["b2", "2", "casa 2", "house_2", "Building #2"])
def test_a_building_is_named_by_id_name_or_number(ref):
    plan = village(3)
    plan.buildings[1].house.name = "house_2"
    assert plan.building(ref).id == "b2"


def test_unknown_building_lists_the_buildings():
    with pytest.raises(ValueError, match=r"no building 'b9'; the buildings are b1 \(cottage\)"):
        village(2).building("b9")


# -- placing buildings --------------------------------------------------------------------------

def test_add_building_on_a_side_keeps_the_gap():
    plan = SitePlan.of(cottage())
    for side, axis, sign in (("north", 1, 1), ("east", 0, 1), ("south", 1, -1), ("west", 0, -1)):
        two = run(plan, {"action": "add_building", "side": side})
        a, b = two.buildings
        assert (b.centre()[axis] - a.centre()[axis]) * sign > 0
        assert siteplan.gap(a, b) == pytest.approx(siteplan.DEFAULT_GAP, abs=0.05)
        assert two.active == "b2"


def test_add_building_moves_on_past_a_taken_place():
    plan = run(SitePlan.of(cottage()), {"action": "add_building", "side": "east"})
    plan = run(plan, {"action": "add_building", "side": "east", "of": "b1"})  # b2 is there
    for a in plan.buildings:
        for b in plan.buildings:
            if a is not b:
                assert siteplan.gap(a, b) >= siteplan.MIN_GAP - 1e-6


def test_copy_is_the_same_house():
    plan = run(village(2), {"action": "rotate_building", "building": "b2", "by": 90},
               {"action": "add_building", "copy": "b2", "side": "north", "of": "b2"})
    b2, b3 = plan.building("b2"), plan.building("b3")
    assert siteplan.key(b2.house) != siteplan.key(b3.house)  # (its own name)
    b3.house.name = b2.house.name
    assert siteplan.key(b2.house) == siteplan.key(b3.house) and b3.rotation == b2.rotation


def test_move_and_rotate_about_the_centre():
    plan = village(2)
    c0 = plan.building("b2").centre()
    plan = run(plan, {"action": "move_building", "building": "b2", "dx": 10, "dy": -2})
    c1 = plan.building("b2").centre()
    assert (c1[0] - c0[0], c1[1] - c0[1]) == pytest.approx((10, -2))
    plan = run(plan, {"action": "rotate_building", "building": "b2", "by": 90})
    b = plan.building("b2")
    assert b.rotation == 90 and b.centre() == pytest.approx(c1, abs=1e-4)
    assert b.to_local(*b.to_world(3.0, 1.5)) == pytest.approx((3.0, 1.5))
    plan = run(plan, {"action": "move_building", "building": "b2", "x": 40, "y": 5})
    assert plan.building("b2").centre() == pytest.approx((40, 5), abs=1e-4)


def test_the_only_building_does_not_move():
    with pytest.raises(cmds.CommandError, match="only this building"):
        run(SitePlan.of(cottage()), {"action": "move_building", "dx": 3})
    with pytest.raises(cmds.CommandError, match="only this building"):
        run(SitePlan.of(cottage()), {"action": "remove_building"})


# -- validation and rules -----------------------------------------------------------------------

def test_overlapping_buildings_are_refused():
    plan = village(2)
    b1 = plan.building("b1")
    with pytest.raises(cmds.CommandError, match="overlaps building b1"):
        run(plan, {"action": "move_building", "building": "b2", "x": b1.centre()[0] + 3, "y": b1.centre()[1]})
    # walls that touch (a terrace of houses) are allowed: only a warning
    a, b = plan.buildings
    ax0, ay0, ax1, ay1 = a.bounds()
    bx0, by0, bx1, by1 = b.bounds()
    touching = run(plan, {"action": "move_building", "building": "b2",
                          "x": ax1 + a.wall() + b.wall() + (bx1 - bx0) / 2.0, "y": (ay0 + ay1) / 2.0})
    assert siteplan.gap(*touching.buildings) == pytest.approx(0.0, abs=1e-3)
    codes = {p.code for p in rules.check_site(touching)}
    assert {"buildings_too_close", "roofs_overlap"} <= codes


def test_cross_building_rules():
    plan = village(2)
    assert not [p for p in rules.check_site(plan) if p.other]  # 6 m apart: fine
    near = run(plan, {"action": "move_building", "building": "b2", "dx": -4})  # 2 m
    close = [p for p in rules.check_site(near) if p.code == "buildings_too_close"]
    assert len(close) == 1 and close[0].building == "b1" and close[0].other == "b2"
    assert close[0].value == pytest.approx(2.0, abs=0.05) and close[0].to_dict()["other"] == "b2"
    eaves = [p for p in rules.check_site(near) if p.code == "roofs_overlap"]
    assert eaves == [] or eaves[0].severity == "error"
    # the problems of each house carry their building; one building: exactly rules.check
    assert all(p.building for p in rules.check_site(near))
    h = cottage()
    assert [p.to_dict() for p in rules.check_site(SitePlan.of(h))] == [p.to_dict() for p in rules.check(h)]


def test_rules_added_by_an_edit_name_the_building():
    plan = village(2)
    before = rules.check_site(plan)
    after = rules.check_site(run(plan, {"action": "create_room", "building": "b2", "side": "east"}))
    new = rules.added(before, after)
    assert new and all(p.building == "b2" for p in new)


# -- the commands of a house, in a site ----------------------------------------------------------

def test_house_tools_work_on_the_active_building_or_the_named_one():
    plan = village(2)  # b2 active
    one = run(plan, {"action": "add_window"})
    assert one.building("b1").house.to_dict() == plan.building("b1").house.to_dict()
    assert one.building("b2").house.to_dict() != plan.building("b2").house.to_dict()
    other = run(plan, {"action": "add_window", "building": "b1"})
    assert other.building("b2").house.to_dict() == plan.building("b2").house.to_dict()
    # an edit of one building keeps the other house object (an undo history shares it)
    assert other.building("b2").house is plan.building("b2").house
    # a batch over two buildings is all or nothing
    with pytest.raises(cmds.CommandError, match="command 2"):
        run(plan, {"action": "add_window", "building": "b1"}, {"action": "delete_room", "building": "b2",
                                                                "name": "nope"})


def test_a_shift_of_the_house_coordinates_does_not_move_the_building():
    plan = run(village(2), {"action": "rotate_building", "building": "b2", "by": 90})
    b = plan.building("b2")
    room = b.house.floors[0].rooms[0]
    where = b.to_world(room.x, room.y)
    plan = run(plan, {"action": "create_room", "building": "b2", "side": "west"})  # x < 0 -> shift
    b = plan.building("b2")
    same = next(r for r in b.house.floors[0].rooms if r.name == room.name)
    assert (same.x, same.y) != (room.x, room.y)  # its coordinates moved...
    assert b.to_world(same.x, same.y) == pytest.approx(where, abs=1e-3)  # ...it did not
    assert "_shift" not in b.house.__dict__


def test_environment_tools_change_the_shared_ground():
    plan = village(2)
    trees = run(plan, {"action": "add_tree", "count": 4})
    assert trees.ground.tree_count == plan.ground.tree_count + 4
    assert trees.building("b2").house.to_dict() == plan.building("b2").house.to_dict()
    placed = run(plan, {"action": "add_tree", "x": -10, "y": -10})
    assert placed.ground.terrain.trees[-1].x == -10
    inside = plan.building("b2").centre()
    with pytest.raises(cmds.CommandError, match="cannot stand on the house"):
        run(plan, {"action": "add_tree", "x": inside[0], "y": inside[1]})
    site = run(plan, {"action": "set_site", "zone": "B4", "north": 30},
               {"action": "modify_house", "trees": 9, "seed": 5, "roof_pitch": 40})
    assert site.ground.site.zone == "B4" and site.ground.tree_count == 9 and site.ground.seed == 5
    assert site.building("b2").house.site is None and site.building("b2").house.roof.pitch == 40


def test_each_building_has_its_own_north_for_the_studies():
    plan = run(village(2), {"action": "set_site", "zone": "D3", "north": 10},
               {"action": "rotate_building", "building": "b2", "by": 90})
    assert plan.standalone("b1").site.north == 10
    assert plan.standalone("b2").site.north == pytest.approx(280)
    assert plan.standalone("b2").site.zone == "D3"
    a, b = energy.study(plan.standalone("b1")), energy.study(plan.standalone("b2"))
    assert a["zone"] == b["zone"]
    # the house in the plan keeps no environment (the ground has it)
    assert plan.building("b2").house.site is None


def test_set_house_json_of_a_site_replaces_the_whole_site():
    target = village(3)
    plan = run(SitePlan.of(cottage()), {"action": "set_house_json", "house": target.to_dict()})
    assert plan.to_dict() == target.to_dict()
    with pytest.raises(cmds.CommandError, match="two buildings are named cottage"):
        run(target, {"action": "set_house_json", "house": cottage().to_dict(), "building": "b3"})
    small = House.load(os.path.join(EXAMPLES, "small_house.json")).to_dict()
    one = run(target, {"action": "set_house_json", "house": small, "building": "b3"})
    assert one.building("b3").house.name == "small_house" and one.building("b3").house.site is None


def test_collapse_moves_the_trees_into_the_last_house():
    plan = run(village(2), {"action": "add_tree", "x": 30, "y": 1})
    b2 = plan.building("b2")
    local = b2.to_local(30, 1)
    one = run(plan, {"action": "remove_building", "building": "b1"})
    assert one.single and one.buildings[0].id == "b1" and one.buildings[0].x == 0
    tree = one.house.terrain.trees[-1]
    assert (tree.x, tree.y) == pytest.approx(local, abs=1e-3)
    assert SitePlan.from_dict(one.to_dict()).to_dict() == one.house.to_dict()


def test_labels_say_the_building():
    plan = village(2)
    assert cmds.label([{"action": "create_room"}], plan) == "b2: create_room"
    assert cmds.label([{"action": "add_window", "building": "b1"}], plan) == "b1: add_window"
    assert cmds.label([{"action": "add_tree"}], plan) == "add_tree"
    assert cmds.label([{"action": "create_room"}], SitePlan.of(cottage())) == "create_room"


# -- the ground -------------------------------------------------------------------------------

def test_site_layout_keeps_clear_of_every_building():
    plan = run(village(3), {"action": "rotate_building", "building": "b3", "by": 30},
               {"action": "add_tree", "count": 20})
    lay = SiteLayout(plan)
    assert len(lay.pads()) == 3 and len(lay.paths) >= 1
    for t in lay.trees():
        assert not lay.inside_house(t["x"], t["y"])
        assert lay.pad_distance(t["x"], t["y"]) > 2.0
    for b in plan.buildings:  # flat under every building
        cx, cy = b.centre()
        assert lay.height(cx, cy) == 0.0
    for path in lay.paths:  # a path stops before another building's pad
        start = path[0]
        own = min(lay.parts, key=lambda p: p[1].pad_distance(*p[0].to_local(*start)))[0]
        for x, y in path:
            for b, part in lay.parts:
                if b is not own:
                    assert part.pad_distance(*b.to_local(x, y)) >= 0.8
    props = lay.props()
    assert props and all(not lay.inside_house(p["x"], p["y"], margin=0.0) for p in props
                         if p["kind"] != "bush")
    # the terrain grows to hold every building
    x0, y0, x1, y1 = plan.bounds()
    assert lay.half >= max(x1 - x0, y1 - y0) / 2.0


def test_geometry_key_ignores_the_ground():
    plan = village(2)
    k = siteplan.key(plan.building("b1").house)
    moved = run(plan, {"action": "add_tree", "count": 3}, {"action": "move_building", "building": "b2", "dx": 5})
    assert siteplan.key(moved.building("b1").house) == k
