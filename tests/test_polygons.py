"""Polygon rooms and angled walls (PR #22 review point 2, docs/FREE_FORM.md): pure Python."""

import copy
import json
import math
import os
import sys

import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if REPO not in sys.path:
    sys.path.insert(0, REPO)

from blender.model import House, edits, geom2d  # noqa: E402
from blender.model.house import Room, ValidationError  # noqa: E402
from blender.physics import envelope as env_mod  # noqa: E402

EXAMPLES = os.path.join(REPO, "examples")
BAY = [[12, 0], [14, 1.5], [14, 4.5], [12, 6]]  # a bay east of the cottage's kitchen


def cottage():
    return House.load(os.path.join(EXAMPLES, "cottage.json"))


def run(h, operation, *args, **kwargs):
    work = copy.deepcopy(h)
    text = operation(work, *args, **kwargs)
    edits.snap(work)
    work.validate()
    again = House.from_json(work.to_json())
    again.validate()
    assert again.to_dict() == work.to_dict()
    return work, text


def bay_house():
    h, _ = run(cottage(), edits.create_room, name="mirador", points=BAY)
    return h


@pytest.mark.parametrize("name", ["cottage", "medieval_house", "small_house"])
def test_old_json_unchanged(name):
    raw = json.load(open(os.path.join(EXAMPLES, name + ".json")))
    h = House.from_dict(raw)
    assert not any(r.is_polygon for f in h.floors for r in f.rooms)
    out = h.to_dict()
    assert all("points" not in r for f in out["floors"] for r in f["rooms"])
    assert House.from_dict(out).to_dict() == out


def test_polygon_room_round_trip_and_normalisation():
    r = Room(name="a").set_polygon([(4, 0), (0, 0), (0, 3)])  # clockwise -> turned
    assert geom2d.area(r.points) > 0 and r.is_polygon
    assert (r.x, r.y, r.width, r.depth) == (0, 0, 4, 3)
    d = r.to_dict()
    assert d["points"][0] == [0.0, 0.0] and Room.from_dict(d).to_dict() == d
    rect = Room(name="b").set_polygon([(1, 1), (5, 1), (5, 4), (3, 4), (1, 4)])  # collinear corner
    assert not rect.is_polygon and (rect.x, rect.y, rect.width, rect.depth) == (1, 1, 4, 3)
    assert "points" not in rect.to_dict()
    moved = Room.from_dict(d)
    moved.x += 2
    assert moved.points[0] == (2.0, 0.0)


def test_polygon_validation():
    with pytest.raises(ValidationError, match="cross"):
        Room(name="z").set_polygon([(0, 0), (4, 4), (4, 0), (0, 4)]).validate()
    with pytest.raises(ValidationError, match="shorter"):
        Room(name="s").set_polygon([(0, 0), (4, 0), (4, 3), (0.1, 3.1), (0, 3)]).validate()
    h = cottage()
    with pytest.raises(ValueError, match="overlap"):
        edits.create_room(copy.deepcopy(h), name="x", points=[[10, 1], [14, 1], [12, 4]])


def test_angled_walls_and_ids():
    h = bay_house()
    walls = {w.id: w for w in h.floor(0).walls()}
    assert {"L0_mirador:e0", "L0_mirador:e2", "L0_mirador:east"} <= set(walls)
    assert walls["L0_cocina:east"].rooms == ("cocina", "mirador")  # shared with the kitchen
    e0 = walls["L0_mirador:e0"]
    assert e0.start == (12.0, 0.0) and e0.end == (14.0, 1.5) and abs(e0.length - 2.5) < 1e-9
    # every id of the old rooms is the same as before
    old = {w.id for w in cottage().floor(0).walls()}
    assert old - {"L0_cocina:east"} <= set(walls)


def test_two_polygons_share_an_angled_wall():
    h = House.simple(10, 8)
    h, _ = run(h, edits.create_room, name="a", points=[[10, 0], [13, 0], [11, 4], [10, 4]])
    h, _ = run(h, edits.create_room, name="b", points=[[13, 0], [15, 0], [15, 4], [11, 4]])
    shared = [w for w in h.floor(0).walls() if set(w.rooms) == {"a", "b"}]
    assert len(shared) == 1 and abs(shared[0].length - math.hypot(2, 4)) < 1e-9
    assert not shared[0].exterior


def test_outward_of_a_concave_room():
    h = House.simple(10, 8)
    f = h.floor(0)
    f.doors.clear()
    f.windows.clear()
    f.rooms[0].set_polygon([(0, 0), (10, 0), (10, 8), (5, 8), (5, 4), (0, 4)])  # an L
    h.validate()
    for w in f.walls():
        nx, ny = f.outward(w)
        cx, cy = w.centre
        assert not f.rooms[0].contains(cx + nx * 0.05, cy + ny * 0.05), w.id
        assert f.rooms[0].contains(cx - nx * 0.05, cy - ny * 0.05), w.id


def test_split_at_an_angle_and_merge_back():
    h, text = run(cottage(), edits.create_wall, "salon", start=[0, 1], end=[7, 5], name="rincon")
    f = h.floor(0)
    salon, rincon = f.room("salon"), f.room("rincon")
    assert salon.is_polygon and rincon.is_polygon
    assert abs(salon.area + rincon.area - 42) < 1e-6
    assert geom2d.cross((0, 1), (7, 5), rincon.centre) < 0  # the new part is on the right
    wall = next(w for w in f.walls() if set(w.rooms) == {"rincon", "salon"})
    assert wall.id.startswith("L0_rincon:e") or wall.id.startswith("L0_salon:e")
    h2, _ = run(h, edits.delete_wall, wall.id)
    back = h2.floor(0).room("rincon" if "rincon" < "salon" else "salon")
    assert not back.is_polygon and (back.width, back.depth) == (7.0, 6.0)  # a rectangle again
    with pytest.raises(ValueError, match="does not cut"):
        edits.create_wall(copy.deepcopy(cottage()), "salon", start=[20, 20], end=[21, 25])


def test_split_a_polygon_by_x():
    h, _ = run(bay_house(), edits.create_wall, "mirador", x=13, name="punta")
    assert abs(h.floor(0).room("mirador").area + h.floor(0).room("punta").area - 9.0) < 1e-6


def test_move_an_angled_wall_and_a_polygon_room():
    h = bay_house()
    h2, _ = run(h, edits.modify_wall, "L0_mirador:east", offset=0.5)
    assert h2.floor(0).room("mirador").bounds[2] == 14.5
    h3, _ = run(h, edits.modify_wall, "L0_mirador:e0", offset=0.3)  # out (the right of start -> end)
    assert h3.floor(0).room("mirador").area != h.floor(0).room("mirador").area
    h4, _ = run(h, edits.move_room, "mirador", dx=0, dy=4)
    assert h4.floor(0).room("mirador").points[0] == (12.0, 4.0)
    h5, _ = run(h, edits.resize_room, "mirador", width=3)
    assert h5.floor(0).room("mirador").bounds == (12.0, 0.0, 15.0, 6.0)


def test_rectangles_move_as_before_next_to_a_polygon():
    h = bay_house()
    wall = next(w["id"] for w in edits.walls(h) if set(w["rooms"]) == {"cocina", "salon"})
    h2, _ = run(h, edits.modify_wall, wall, offset=1)
    assert (h2.floor(0).room("salon").width, h2.floor(0).room("cocina").width) == (8.0, 4.0)


def test_openings_on_an_angled_wall_survive_a_move():
    h, _ = run(bay_house(), edits.add_window, wall="L0_mirador:e0", position=0.5, size="small")
    win = next(w for w in h.floor(0).windows if w.wall == "L0_mirador:e0")
    h2, text = run(h, edits.move_room, "mirador", dx=0, dy=0.5)
    assert any(w.wall == "L0_mirador:e0" for w in h2.floor(0).windows), text
    assert win.position == 0.5


def test_more_floors_copy_the_polygon():
    h, _ = run(bay_house(), edits.set_floors, 2)
    assert h.floor(1).room("upper_mirador").is_polygon


def test_shift_to_origin_moves_polygons():
    h, _ = run(cottage(), edits.create_room, name="proa", points=[[0, 0], [-2, 3], [0, 6]])
    assert min(r.x for r in h.floor(0).rooms) == 0.0
    assert (0.0, 3.0) in h.floor(0).room("proa").points and h.floor(0).room("salon").x == 2.0


def test_envelope_orientation_of_angled_walls():
    h = bay_house()
    e = env_mod.envelope(h)
    orients = {s.orientation for s in e.surfaces if s.kind == "wall"}
    assert {"NE", "SE"} <= orients or {"E"} <= orients, orients
    # the azimuth of the bay's south-east face: normal (0.6, -0.8) -> 143 degrees
    f = h.floor(0)
    w = next(w for w in f.walls() if w.id == "L0_mirador:e0")
    assert abs(env_mod.azimuth(f, w) - math.degrees(math.atan2(0.6, -0.8))) < 1e-6


def test_geom2d_outline_and_overlap():
    a = geom2d.rectangle(0, 0, 4, 3)
    b = geom2d.rectangle(4, 0, 6, 5)
    loops = geom2d.outline([a, b])
    assert len(loops) == 1 and abs(geom2d.area(loops[0]) - 22) < 1e-9 and len(loops[0]) == 6
    assert geom2d.overlap_area(a, b) == 0
    assert abs(geom2d.overlap_area(a, geom2d.rectangle(3, 2, 5, 6)) - 1) < 1e-9
    tri = [(0, 0), (4, 0), (0, 4)]
    assert abs(geom2d.overlap_area(tri, geom2d.rectangle(0, 0, 2, 2)) - 4) < 1e-9
