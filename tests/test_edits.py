"""Tests of the operations of README section 18 (blender.model.edits), pure Python."""

import copy
import os
import sys

import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if REPO not in sys.path:
    sys.path.insert(0, REPO)

from blender.model import House, edits  # noqa: E402

EXAMPLES = os.path.join(REPO, "examples")


def cottage():
    # salon (0,0) 7x6, cocina (7,0) 5x6, dormitorio (0,6) 12x4; footprint 12 x 10
    return House.load(os.path.join(EXAMPLES, "cottage.json"))


def run(h, operation, *args, **kwargs):
    """Like commands.execute: on a copy, kept only if the house validates."""
    work = copy.deepcopy(h)
    text = operation(work, *args, **kwargs)
    work.validate()
    House.from_json(work.to_json()).validate()
    return work, text


def openings(h, level=0):
    f = h.floor(level)
    walls = f.wall_map()
    out = []
    for op in f.openings:
        wall = walls[op.wall]
        x = wall.start[0] + (wall.end[0] - wall.start[0]) * op.position
        y = wall.start[1] + (wall.end[1] - wall.start[1]) * op.position
        out.append((op.kind, round(x, 3), round(y, 3)))
    return sorted(out)


def room(h, name, level=0):
    r = h.floor(level).room(name)
    return (r.x, r.y, r.width, r.depth)


# -- rooms -------------------------------------------------------------------------------


def test_create_room_builds_on_to_the_east_and_grows_the_footprint():
    h, text = run(cottage(), edits.create_room, width=4, depth=3)
    assert room(h, "room_4") == (12, 0, 4, 3)
    assert (h.width, h.depth) == (16, 10)
    # the window of the kitchen's east wall is inside the house now: removed, and said so
    assert "removed: window on L0_cocina:east" in text
    assert ("window", 12.0, 3.0) not in openings(h)
    h, _ = run(h, edits.create_room, name="porch", x=0, y=10, width=5, depth=2)
    assert room(h, "porch") == (0, 10, 5, 2) and h.depth == 12


def test_a_room_west_or_south_of_the_house_moves_the_house():
    """x or y < 0 (a room drawn in the 3D view west / south of the house): every room of every
    floor moves east / north so that the house starts at (0, 0) again; openings stay put."""
    before = openings(cottage())
    h, text = run(cottage(), edits.create_room, name="porch", x=-3, y=-2, width=3, depth=4)
    assert room(h, "porch") == (0, 0, 3, 4) and room(h, "salon") == (3, 2, 7, 6)
    assert (h.width, h.depth) == (15, 12) and "removed" not in text
    assert openings(h) == sorted((k, x + 3, y + 2) for k, x, y in before)
    # moving a room past (0, 0) and dragging the west wall out do the same
    h, _ = run(cottage(), edits.move_room, name="dormitorio", dx=-2)
    assert room(h, "dormitorio") == (0, 6, 12, 4) and room(h, "salon")[0] == 2 and h.width == 14
    h, _ = run(cottage(), edits.modify_wall, wall="L0_dormitorio:west", offset=-1.5)
    assert room(h, "dormitorio") == (0, 6, 13.5, 4) and room(h, "salon") == (0, 0, 8.5, 6)
    assert edits.shift_to_origin(h) == (0.0, 0.0)
    with pytest.raises(ValueError, match="at most 40"):
        run(cottage(), edits.create_room, name="far", x=-30, y=0, width=4, depth=3)


@pytest.mark.parametrize("kwargs,message", [
    (dict(name="shed", x=1, y=1), "overlap"),
    (dict(name="salon"), "already has a room"),
    (dict(name="a:b"), "room name"),
    (dict(width=0.5), "1.5 to 40"),
    (dict(x=38, y=0), "at most 40"),
    (dict(level=3), "no floor 3"),
])
def test_create_room_errors(kwargs, message):
    with pytest.raises(ValueError, match=message):
        run(cottage(), edits.create_room, **kwargs)


def test_delete_resize_and_move_a_room_keep_the_openings_in_place():
    h = cottage()
    before = openings(h)
    h, _ = run(h, edits.create_room, name="shed", width=3, depth=3)
    h, text = run(h, edits.resize_room, "shed", width=4)
    assert room(h, "shed") == (12, 0, 4, 3) and h.width == 16
    h, text = run(h, edits.move_room, "shed", dy=2)
    assert room(h, "shed") == (12, 2, 4, 3) and text == "room shed at (12, 2)"
    assert run(h, edits.move_room, "shed", y=2)[1] is None  # nothing changed
    h, text = run(h, edits.delete_room, "shed")
    assert text == "deleted room shed"
    # every opening but the one that went inside is where it was
    assert set(openings(h)) == set(before) - {("window", 12.0, 3.0)}
    with pytest.raises(ValueError, match="only room"):
        run(House.simple(10, 8), edits.delete_room, House.simple(10, 8).floors[0].rooms[0].name)
    with pytest.raises(ValueError, match="no room 'attic'"):
        run(cottage(), edits.delete_room, "attic")


def test_a_bigger_room_keeps_its_windows_where_they_were():
    h, _ = run(cottage(), edits.resize_room, "dormitorio", depth=5)
    assert h.depth == 11
    kinds = openings(h)
    # the two north windows moved out with the wall (same place along it), the rest stayed
    assert ("window", 3.6, 11.0) in kinds and ("window", 8.4, 11.0) in kinds
    assert ("door", 2.45, 0.0) in kinds


# -- walls -------------------------------------------------------------------------------


def test_create_wall_splits_a_room_and_delete_wall_joins_it_again():
    h = cottage()
    before = openings(h)
    h, text = run(h, edits.create_wall, "salon", x=3)
    assert room(h, "salon") == (0, 0, 3, 6) and room(h, "salon_2") == (3, 0, 4, 6)
    assert openings(h) == before  # the door and the windows did not move
    wall = next(w for w in edits.walls(h) if set(w["rooms"]) == {"salon", "salon_2"})
    assert not wall["exterior"] and wall["start"] == [3.0, 0.0] and wall["length"] == 6
    h, _ = run(h, edits.add_door, wall["id"])
    h, text = run(h, edits.delete_wall, wall["id"])
    assert room(h, "salon") == (0, 0, 7, 6) and "salon_2" not in [r.name for r in h.floors[0].rooms]
    assert "door on %s" % wall["id"] in text
    assert openings(h) == before


@pytest.mark.parametrize("operation,args,message", [
    (edits.create_wall, ("salon",), "give x"),
    (edits.delete_wall, ("L0_salon:south",), "exterior wall"),
    (edits.delete_wall, ("L0_nope:south",), "no wall"),
])
def test_wall_errors(operation, args, message):
    with pytest.raises(ValueError, match=message):
        run(cottage(), operation, *args)
    with pytest.raises(ValueError, match="1.5 m on each side"):
        run(cottage(), edits.create_wall, "salon", x=6.5)
    # dormitorio (12 m) and salon (7 m) do not make a rectangle: since polygon rooms
    # (docs/FREE_FORM.md) they make an L-shaped room
    wall = next(w["id"] for w in edits.walls(cottage()) if set(w["rooms"]) == {"dormitorio", "salon"})
    h, _ = run(cottage(), edits.delete_wall, wall)
    assert sorted(r.name for r in h.floor(0).rooms) == ["cocina", "dormitorio"]
    merged = h.floor(0).room("dormitorio")
    assert merged.is_polygon and len(merged.points) == 6 and abs(merged.area - (48 + 42)) < 1e-6


def test_modify_wall_moves_the_rooms_on_both_sides_and_sets_its_floor():
    h = cottage()
    wall = next(w["id"] for w in edits.walls(h) if set(w["rooms"]) == {"cocina", "salon"})
    h, text = run(h, edits.modify_wall, wall, offset=-1)
    assert room(h, "salon") == (0, 0, 6, 6) and room(h, "cocina") == (6, 0, 6, 6)
    # the line between the ground rooms and the bedroom: all of it moves, no gap opens
    line = next(w["id"] for w in edits.walls(h) if set(w["rooms"]) == {"dormitorio", "salon"})
    h, _ = run(h, edits.modify_wall, line, offset=0.5)
    assert room(h, "salon")[3] == room(h, "cocina")[3] == 6.5 and room(h, "dormitorio")[1] == 6.5
    # an exterior wall moves out: the footprint grows
    h, _ = run(h, edits.modify_wall, "L0_dormitorio:north", offset=1)
    assert room(h, "dormitorio")[3] == 4.5 and h.depth == 11
    h, text = run(h, edits.modify_wall, "L0_salon:west", thickness=0.3, height=3.2)
    assert (h.floors[0].wall_thickness, h.floors[0].height) == (0.3, 3.2)
    with pytest.raises(ValueError, match="at least 1.5"):
        run(h, edits.modify_wall, wall, offset=5.5)
    with pytest.raises(ValueError, match="0.1 to 0.6"):
        run(h, edits.modify_wall, wall, thickness=1)


# -- doors and windows -------------------------------------------------------------------


def test_windows_and_doors_on_a_wall_or_anywhere():
    h = cottage()
    h, text = run(h, edits.add_window, "L0_cocina:south", position=0.5, width=1.2, sill=1.0)
    assert text == "a window on L0_cocina:south"
    w = h.floors[0].windows[-1]
    assert (w.wall, w.position, w.width, w.sill) == ("L0_cocina:south", 0.5, 1.2, 1.0)
    h, text = run(h, edits.add_door)
    assert text.startswith("a door on L0_") and len(h.floors[0].doors) == 2
    h, text = run(h, edits.remove_door)
    assert text == "one door less" and len(h.floors[0].doors) == 1
    h, text = run(h, edits.remove_window, "L0_dormitorio:north", position=0.8)
    assert text == "removed the window at 0.7 of L0_dormitorio:north"
    assert [o.position for o in h.floors[0].windows if o.wall == "L0_dormitorio:north"] == [0.3]
    with pytest.raises(ValueError, match="no door"):
        run(h, edits.remove_door, "L0_cocina:east")
    with pytest.raises(ValueError, match="overlapping"):
        run(h, edits.add_window, "L0_salon:south", position=0.35)  # on the door
    with pytest.raises(ValueError, match="give the wall"):
        run(h, edits.add_window, position=0.5)


# -- roof and environment ----------------------------------------------------------------


def test_roof():
    h, text = run(cottage(), edits.create_roof, pitch=45)
    assert (h.roof.type, h.roof.pitch, h.roof.overhang) == ("gable", 45, 0.5)
    h, text = run(h, edits.modify_roof, overhang=0.9, ridge_axis="y")
    assert text == "gable roof, pitch 45, overhang 0.9 m, ridge y"
    assert run(h, edits.modify_roof, pitch=45)[1] is None
    assert run(h, edits.modify_roof, type="hip")[0].roof.type == "hip"  # any roof (FREE_FORM.md)
    for kwargs, message in ((dict(type="tower"), "the roofs are"), (dict(pitch=80), "10 to 60"),
                            (dict(overhang=3), "0 to 2")):
        with pytest.raises(ValueError, match=message):
            run(h, edits.create_roof, **kwargs)


def test_environment():
    h, text = run(cottage(), edits.create_terrain, size=60, relief=1.5, path=False, garden=8)
    assert (h.terrain.size, h.terrain.relief, h.terrain.path, h.terrain_margin) == (60, 1.5, False, 8)
    h, text = run(h, edits.add_path)
    assert text == "path" and h.terrain.path
    before = h.tree_count
    h, text = run(h, edits.add_tree, 3)
    assert h.tree_count == before + 3
    h, text = run(h, edits.add_vegetation, grass=False, rocks=20, trees=4)
    assert (h.terrain.grass, h.terrain.rocks, h.tree_count) == (False, 20, 4)
    assert text == "no grass, 20 rocks, 4 trees"
    for operation, kwargs, message in ((edits.create_terrain, dict(size=5), "10 to 400"),
                                       (edits.add_tree, dict(count=100), "at most 60"),
                                       (edits.add_vegetation, dict(rocks=-1), "0 to 500")):
        with pytest.raises(ValueError, match=message):
            run(h, operation, **kwargs)


def test_walls_list_every_wall_with_its_openings():
    listed = edits.walls(cottage())
    ids = [w["id"] for w in listed]
    assert len(ids) == len(set(ids)) and "L0_salon:south" in ids
    south = next(w for w in listed if w["id"] == "L0_salon:south")
    assert (south["exterior"], south["doors"], south["windows"], south["length"]) == (True, 1, 1, 7)
    assert sum(w["windows"] + w["doors"] for w in listed) == len(cottage().floors[0].openings)


# -- Milestone 5: what the structured commands of the natural language need -----------------


def test_create_room_on_a_side():
    h, _ = run(cottage(), edits.create_room, name="porch", width=4, depth=2, side="north")
    assert h.floor(0).room("porch").bounds == (0, 10, 4, 12) and (h.width, h.depth) == (12, 12)
    before = openings(cottage())
    h, text = run(cottage(), edits.create_room, name="porch", width=4, depth=2, side="south")
    # the house moved 2 m north to make room; its doors and windows went with it
    assert h.floor(0).room("porch").bounds == (0, 0, 4, 2) and h.floor(0).room("salon").bounds[1] == 2
    assert (h.width, h.depth) == (12, 12) and len(openings(h)) == len(before)
    h, _ = run(cottage(), edits.create_room, name="shed", width=3, depth=3, side="west")
    assert h.floor(0).room("shed").bounds == (0, 0, 3, 3) and h.floor(0).room("salon").bounds[0] == 3
    with pytest.raises(ValueError, match="side or x and y"):
        run(cottage(), edits.create_room, x=0, y=10, side="north")
    with pytest.raises(ValueError, match="side is"):
        run(cottage(), edits.create_room, side="up")


def test_resize_room_by_a_delta_and_push():
    h, _ = run(cottage(), edits.resize_room, "dormitorio", depth_delta=1)
    assert h.floor(0).room("dormitorio").bounds == (0, 6, 12, 11) and h.depth == 11
    with pytest.raises(ValueError, match="overlap"):  # the kitchen is in the way...
        run(cottage(), edits.resize_room, "salon", width_delta=1.5)
    h, text = run(cottage(), edits.resize_room, "salon", width_delta=1.5, push=True)  # ...or moves
    assert h.floor(0).room("salon").bounds == (0, 0, 8.5, 6)
    assert h.floor(0).room("cocina").bounds == (8.5, 0, 13.5, 6) and "moved cocina" in text
    h, _ = run(h, edits.resize_room, "salon", width_delta=-1.5, push=True)
    assert h.floor(0).room("cocina").bounds == (7, 0, 12, 6)
    with pytest.raises(ValueError, match="not both"):
        run(cottage(), edits.resize_room, "salon", width=8, width_delta=1)


def test_windows_and_doors_of_a_room():
    h, text = run(cottage(), edits.add_window, room="dormitorio", count=2, size="large")
    f = h.floor(0)
    walls = {w["id"]: w for w in edits.walls(h)}
    new = f.windows[-2:]
    assert all("dormitorio" in walls[w.wall]["rooms"] and walls[w.wall]["exterior"] for w in new)
    assert all((w.width, w.height) == edits.WINDOW_SIZES["large"] for w in new)
    assert text.startswith("2 windows")
    with pytest.raises(ValueError, match="no room cocina has room"):
        run(cottage(), edits.add_window, room="cocina", count=12, size="large")
    h, text = run(cottage(), edits.add_door, room="cocina")
    assert walls[h.floor(0).doors[-1].wall]["exterior"] and "cocina" in walls[h.floor(0).doors[-1].wall]["rooms"]
    n = len(h.floor(0).windows)
    h, text = run(h, edits.remove_window, room="salon", count=1)
    assert len(h.floor(0).windows) == n - 1 and text == "one window less in salon"
    with pytest.raises(ValueError, match="wall or a room"):
        run(cottage(), edits.add_window, wall="L0_salon:south", room="salon")


def test_change_house_is_create_and_modify_house():
    h = cottage()
    done = edits.change_house(h, EXAMPLES, floors=2, area=120, bedrooms=3, language="es")
    assert done == ["2 floor(s)", "120 m2 (8.5 x 7.1 m)", "3 bedrooms"]
    assert [r.name for r in h.floor(0).rooms] == ["salon", "cocina"]
    with pytest.raises(ValueError, match="unknown change"):
        edits.change_house(h, EXAMPLES, colour="red")


def test_a_scandinavian_house_has_no_stone_walls():
    """Painted timber (README section 23): set_style turns the stones off; one undo brings them back."""
    h = House.load(os.path.join(EXAMPLES, "cottage.json"))
    assert h.stone_walls is True
    assert edits.set_style(h, "nórdico".replace("ó", "o")) == "style scandinavian (no stone walls)"
    assert h.style == "scandinavian" and h.stone_walls is False
    assert edits.set_style(h, "escandinava") is None
