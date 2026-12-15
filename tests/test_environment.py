"""The environment model and layout (README sections 14 and 15), without Blender.

``Terrain`` is part of the HouseModel and :mod:`blender.environment.layout` is
pure Python: heights, the path, the zones and where every prop stands are
checked here with plain pytest.
"""

from __future__ import annotations

import math
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from blender.environment import layout as layout_mod  # noqa: E402
from blender.environment.layout import Layout  # noqa: E402
from blender.model import House, Terrain, ValidationError  # noqa: E402

EXAMPLES = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "examples")


def cottage(**terrain):
    house = House.load(os.path.join(EXAMPLES, "cottage.json"))
    for key, value in terrain.items():
        setattr(house.terrain, key, value)
    house.validate()
    return house


# -- the model ------------------------------------------------------------------


def test_terrain_defaults_follow_the_readme():
    terrain = Terrain()
    assert (terrain.size, terrain.resolution) == (50.0, 64)


def test_terrain_round_trips_and_old_json_gets_the_defaults():
    house = cottage(size=60.0, resolution=80, relief=1.5, path=False, grass=False, rocks=3)
    again = House.from_json(house.to_json())
    assert again.terrain == house.terrain
    data = house.to_dict()
    del data["terrain"]
    assert House.from_dict(data).terrain == Terrain()


@pytest.mark.parametrize("field,value", [("size", 5.0), ("resolution", 4), ("relief", -1.0),
                                         ("relief", 20.0), ("rocks", -1)])
def test_terrain_validation(field, value):
    house = cottage()
    setattr(house.terrain, field, value)
    with pytest.raises(ValidationError):
        house.validate()


def test_schema_knows_the_terrain():
    import json

    schema = json.load(open(os.path.join(os.path.dirname(EXAMPLES), "mcp", "schemas",
                                         "house_schema.json")))
    props = schema["$defs"]["terrain"]["properties"]
    assert set(props) == set(Terrain().to_dict()) | {"trees"}  # trees: only when placed by hand
    assert schema["properties"]["terrain"] == {"$ref": "#/$defs/terrain"}
    try:
        import jsonschema
    except ImportError:
        return
    for name in ("small_house", "cottage", "medieval_house"):
        jsonschema.validate(json.load(open(os.path.join(EXAMPLES, name + ".json"))), schema)
        jsonschema.validate(House.load(os.path.join(EXAMPLES, name + ".json")).to_dict(), schema)


# -- the layout ----------------------------------------------------------------------


def test_layout_is_deterministic_and_follows_the_seed():
    a = Layout(cottage()).props()
    b = Layout(cottage()).props()
    assert a == b
    house = cottage()
    house.seed += 1
    assert Layout(house).props() != a


@pytest.mark.parametrize("count", [0, 1, 6, 20])
def test_exactly_tree_count_trees(count):
    house = cottage()
    house.tree_count = count
    trees = Layout(house).trees()
    assert len(trees) == count
    assert all(t["kind"] in layout_mod.TREE_KINDS for t in trees)


def test_trees_keep_off_the_house_and_the_path():
    house = cottage()
    house.tree_count = 25
    layout = Layout(house)
    for tree in layout.trees():
        assert layout.pad_distance(tree["x"], tree["y"]) >= 2.5
        assert layout.path_distance(tree["x"], tree["y"]) >= 1.7


def test_the_pad_under_the_house_is_flat_and_hills_stay_low():
    house = cottage(relief=1.2)
    layout = Layout(house)
    x0, y0, x1, y1 = house.footprint()
    for i in range(11):
        for j in range(11):
            x = x0 - 1.0 + (x1 - x0 + 2.0) * i / 10
            y = y0 - 1.0 + (y1 - y0 + 2.0) * j / 10
            assert layout.height(x, y) == 0.0
    heights = [layout.height(layout.centre[0] + dx, layout.centre[1] + dy)
               for dx in range(-24, 25, 2) for dy in range(-24, 25, 2)]
    assert max(heights) > 0.2
    assert min(heights) >= 0.0 and max(heights) <= 1.2 * 1.4


def test_relief_zero_is_flat():
    layout = Layout(cottage(relief=0.0))
    assert all(layout.height(x, y) == 0.0 for x in range(-20, 30, 3) for y in range(-20, 30, 3))


def test_path_starts_at_the_front_door_and_reaches_the_edge():
    house = cottage()
    layout = Layout(house)
    (dx, dy), _ = layout.door
    # the cottage door is on the south wall of the salon, at y = 0
    assert abs(dy + house.floors[0].wall_thickness / 2.0) < 1e-6
    sx, sy = layout.path[0]
    assert math.hypot(sx - dx, sy - dy) < 0.5
    ex, ey = layout.path[-1]
    assert max(abs(ex - layout.centre[0]), abs(ey - layout.centre[1])) > layout.half - 1.0
    assert layout.path_mask(sx, sy - 1.0) > 0.9
    assert layout.grass(sx, sy - 1.0) < 0.1, "grass on the path"


def test_no_path_without_door_or_when_off():
    assert Layout(cottage(path=False)).path == []
    house = cottage()
    for storey in house.floors:
        storey.doors.clear()
    assert Layout(house).path == []


def test_rocks_follow_the_model():
    for count in (0, 5, 30):
        props = Layout(cottage(rocks=count)).rocks()
        assert len(props) == count
        assert all(p["kind"] in ("rock", "rock_b") for p in props)


def test_zones():
    layout = Layout(cottage())
    cx, cy = layout.centre
    assert layout.near_house(cx, cy) == 1.0
    assert layout.grass(cx, cy) == 0.0, "no grass under the house"
    far = [(cx + 15 * math.cos(a / 10), cy + 15 * math.sin(a / 10)) for a in range(63)]
    assert any(layout.forest(x, y) > 0.5 for x, y in far), "no forest zone around the house"
    assert all(0.0 <= layout.rocky(x, y) <= 1.0 for x, y in far)


def test_forest_belt_is_outside_the_garden():
    layout = Layout(cottage())
    belt = layout.forest_belt()
    assert len(belt) > 10
    for tree in belt:
        assert layout.centre_distance(tree["x"], tree["y"]) > layout.garden


def _blocked(layout, tree, camera, target) -> bool:
    """Does the segment camera -> target go through the tree (a cylinder of its crown)?"""
    top, crown = layout_mod.TREE_SIZE[tree["kind"]]
    top, crown = tree["z"] + top * tree["scale"], crown * tree["scale"] * 0.9
    for i in range(1, 250):
        t = i / 250.0
        x, y, z = (c + (g - c) * t for c, g in zip(camera, target))
        if z < top and math.hypot(x - tree["x"], y - tree["y"]) < crown:
            return True
    return False


@pytest.mark.parametrize("name,count", [("small_house", 6), ("cottage", 8), ("cottage", 20),
                                        ("medieval_house", 10)])
def test_no_tree_hides_the_house_from_the_camera_orbit(name, count):
    """A clearing all around: from every point of the orbit the house and its pad are in
    sight (the corners and the middles of the pad's edges, the eaves)."""
    house = House.load(os.path.join(EXAMPLES, f"{name}.json"))
    house.tree_count = count
    layout = Layout(house)
    trees = layout.trees() + layout.forest_belt()
    assert len(trees) > count
    px0, py0, px1, py1 = layout.pad
    xs, ys = (px0, (px0 + px1) / 2, px1), (py0, (py0 + py1) / 2, py1)
    edge = [(x, y) for x in xs for y in ys if (x, y) != (xs[1], ys[1])]
    targets = [(x, y, 0.05) for x, y in edge] + [(x, y, house.total_height) for x, y in edge]
    cx, cy = layout.centre
    near = [t for t in trees if layout.centre_distance(t["x"], t["y"]) < layout.orbit_radius]
    for step in range(36):
        a = math.radians(step * 10)
        camera = (cx + layout.orbit_radius * math.cos(a), cy + layout.orbit_radius * math.sin(a),
                  layout.orbit_height)
        for tree in near:
            for target in targets:
                assert not _blocked(layout, tree, camera, target), (step * 10, tree, target)


def test_the_orbit_ring_frames_the_house_from_above_the_trees():
    layout = Layout(cottage())
    lo, hi = layout_mod.house_bounds(layout.house)
    assert layout.orbit_radius > max(hi[0] - lo[0], hi[1] - lo[1])
    assert layout.orbit_height > hi[2] + 2 * max(top for top, _ in layout_mod.TREE_SIZE.values())


def test_props_stand_on_the_ground():
    layout = Layout(cottage(relief=2.0))
    for prop in layout.props():
        assert prop["z"] == layout.height(prop["x"], prop["y"])
        assert prop["kind"] in layout_mod.KINDS
